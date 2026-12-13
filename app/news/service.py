"""新闻服务层：抓取编排、情绪聚合、健康状态、异步刷新"""
import datetime as dt
import threading
import traceback

from .. import config, database as db
from . import crawler

_lock = threading.Lock()
_busy = False
_last_refresh: dict = {}

# 聚合情绪时的时间衰减半衰期（小时）：越新的新闻权重越高
HALF_LIFE_HOURS = 48.0
# 新闻列表默认每页条数
DEFAULT_PAGE_SIZE = 8


def refresh_news() -> dict:
    """同步抓取并入库（供后台线程/调度调用）。"""
    global _busy, _last_refresh
    with _lock:
        if _busy:
            return {"ok": True, "skipped": True, "reason": "already_running"}
        _busy = True
    try:
        items, health = crawler.fetch_news(
            max_items=config.NEWS_MAX_ITEMS,
            max_age_days=config.NEWS_RETENTION_DAYS,
        )
        inserted = db.upsert_news(items) if items else 0
        db.prune_news(config.NEWS_RETENTION_DAYS)
        _last_refresh = {
            "at": dt.datetime.now().isoformat(timespec="seconds"),
            "fetched": len(items),
            "inserted": inserted,
            "health": health,
            # 少于 3 条视为异常（页面改版/被封），标记降级但保留旧数据
            "degraded": len(items) < 3,
        }
        return {"ok": True, **_last_refresh}
    except Exception as e:
        traceback.print_exc()
        _last_refresh = {
            "at": dt.datetime.now().isoformat(timespec="seconds"),
            "fetched": 0, "inserted": 0, "degraded": True, "error": str(e),
        }
        return {"ok": False, **_last_refresh}
    finally:
        with _lock:
            _busy = False


def refresh_news_async() -> dict:
    """异步触发抓取，立即返回，避免阻塞 HTTP 请求。"""
    with _lock:
        running = _busy

    def _job():
        refresh_news()

    if not running:
        threading.Thread(target=_job, daemon=True, name="fx-news").start()
    return {"ok": True, "refreshing": not running, "already_running": running,
            "last_refresh": _last_refresh}


def _decay(age_hours: float) -> float:
    return 0.5 ** (max(age_hours, 0.0) / HALF_LIFE_HOURS)


def aggregate(hours: int | None = None) -> dict:
    """按时间衰减加权聚合新闻情绪，返回净值与分布。

    net > 0 表示「利多人民币」（升值），net < 0 表示「利空人民币」（贬值）。
    """
    hours = hours or config.NEWS_WINDOW_HOURS
    rows = db.query_news(limit=500, hours=hours)
    if not rows:
        return {"net": 0.0, "count": 0, "bull": 0, "bear": 0, "neutral": 0,
                "weight": 0.0, "by_category": {}, "latest_at": ""}

    now = dt.datetime.now()
    num = den = 0.0
    bull = bear = neutral = 0
    by_cat: dict[str, dict] = {}
    latest_at = ""
    for r in rows:
        try:
            p = dt.datetime.fromisoformat(r["published_at"])
        except Exception:
            continue
        age_h = (now - p).total_seconds() / 3600
        if age_h < 0:
            age_h = 0
        w = max(float(r.get("impact") or 0.2), 0.05) * max(float(r.get("relevance") or 0.2), 0.2) * _decay(age_h)
        s = float(r.get("sentiment") or 0.0)
        num += s * w
        den += w
        if s > 0.1:
            bull += 1
        elif s < -0.1:
            bear += 1
        else:
            neutral += 1
        cat = r.get("category") or "其他"
        c = by_cat.setdefault(cat, {"net": 0.0, "w": 0.0, "n": 0})
        c["net"] += s * w
        c["w"] += w
        c["n"] += 1
        if r["published_at"] > latest_at:
            latest_at = r["published_at"]

    net = round(num / den, 3) if den else 0.0
    cats = {k: {"net": round(v["net"] / v["w"], 3) if v["w"] else 0.0, "count": v["n"]}
            for k, v in by_cat.items()}
    return {
        "net": net, "count": len(rows), "bull": bull, "bear": bear, "neutral": neutral,
        "weight": round(den, 2), "by_category": cats, "latest_at": latest_at,
    }


def get_news(limit: int | None = None, hours: int | None = None,
             page: int | None = None, page_size: int = DEFAULT_PAGE_SIZE) -> dict:
    """对外统一出口：新闻列表（分页）+ 聚合信号 + 健康状态。

    - 列表窗口：最近 NEWS_RETENTION_DAYS 天（默认一周内发布的新闻）；
    - 情绪聚合窗口：hours 或 NEWS_WINDOW_HOURS（默认 72h），与列表窗口解耦；
    - 传 page 走分页（默认每页 8 条）；只传 limit 的旧调用仍按单页返回。
    """
    agg = aggregate(hours)                     # 情绪聚合仍按短窗口（默认 72h）
    list_hours = config.NEWS_RETENTION_DAYS * 24

    if page is None:                           # 兼容 report / 内部单页调用
        size = int(limit or page_size)
        page = 1
    else:
        size = int(page_size)
    size = max(1, min(size, 100))

    total = db.count_news(hours=list_hours)
    pages = max(1, -(-total // size))          # 向上取整
    page = max(1, min(int(page), pages))
    rows = db.query_news(limit=size, hours=list_hours, offset=(page - 1) * size)
    return {
        "items": rows,
        "aggregate": agg,
        "total": total, "page": page, "page_size": size, "pages": pages,
        "health": crawler.health_report(),
        "last_refresh": _last_refresh,
        "stale": bool(_last_refresh.get("degraded")) or not rows,
    }


def latest_signal() -> dict:
    """供 factors / report 使用：只返回聚合信号（轻量）。"""
    return aggregate()
