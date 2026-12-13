"""预警检查 + 可选 webhook 推送"""
import requests
from .. import database as db
from .. import config


def check_alerts(latest: dict[str, float]) -> list[dict]:
    """latest: {market: 当前汇率}，遍历激活预警，命中则标记并推送"""
    fired = []
    for a in db.list_alerts(active_only=True):
        cur = latest.get(a["market"])
        if cur is None:
            continue
        hit = (a["op"] == "above" and cur >= a["threshold"]) or \
              (a["op"] == "below" and cur <= a["threshold"])
        if hit:
            db.mark_triggered(a["id"])
            item = dict(a, current=cur)
            fired.append(item)
            _push_webhook(item)
    return fired


def _push_webhook(item: dict):
    url = config.ALERT_WEBHOOK_URL
    if not url:
        return
    try:
        requests.post(url, json={"type": "rate_alert", "alert": item}, timeout=8)
    except Exception:
        pass
