"""月度汇率展望报告：优先调用 LLM（需配置 OPENAI_API_KEY），否则使用结构化模板引擎"""
import datetime as dt
import json
import re
import requests
from .. import config
from .factors import analyze
from .calendar import upcoming_events

HORIZON_LABELS = {"1W": "1周", "2W": "2周", "4W": "4周", "8W": "8周", "13W": "13周", "26W": "26周"}


def _collect_context(forecasts: dict, series_map: dict, market: str = "CNY") -> dict:
    factors = analyze(series_map)
    events = upcoming_events(4)
    fc = forecasts.get(market, {})
    rows = []
    for h, d in fc.items():
        rows.append({
            "horizon": h, "median_end": d["end"], "p10": d["p10_end"],
            "p90": d["p90_end"], "direction": d["direction"], "confidence": d["confidence"],
        })
    # 新闻舆情上下文（爬虫结果）
    try:
        from ..news import service as news_svc
        news = news_svc.get_news(limit=6)
    except Exception:
        news = {"items": [], "aggregate": {}, "stale": True}
    return {
        "market": market,
        "as_of": str(dt.date.today()),
        "current": fc.get("4W", {}).get("last"),
        "forecast": rows,
        "factor_summary": factors["summary"],
        "top_factors": [
            {k: f.get(k) for k in ("category", "name", "direction", "weight", "summary")}
            for f in factors["factors"][:6]
        ],
        "events": events[:8],
        "news": {
            "aggregate": news.get("aggregate", {}),
            "headlines": [
                {"title": i["title"], "sentiment": i["sentiment"],
                 "category": i["category"], "published_at": i["published_at"]}
                for i in news.get("items", [])[:6]
            ],
        },
    }


def _template_report(ctx: dict) -> str:
    bull = ctx["factor_summary"]["bull_pct"]
    bear = ctx["factor_summary"]["bear_pct"]
    lean = "美元偏强（人民币贬值压力略大）" if bull > bear else "人民币偏强（美元承压）" if bear > bull else "多空相对均衡"
    lines = [
        f"# 美元兑人民币月度展望报告（{ctx['as_of']}）",
        "",
        f"**当前汇率（{ctx['market']}）**：{ctx['current']}",
        "",
        "## 一、核心预测结论",
        "| 期限 | 预测中位 | 80%区间(P10-P90) | 方向 | 置信度 |",
        "|---|---|---|---|---|",
    ]
    for r in ctx["forecast"]:
        lines.append(f"| {HORIZON_LABELS.get(r['horizon'], r['horizon'])} | {r['median_end']} | {r['p10']}–{r['p90']} | {r['direction']} | {r['confidence']}% |")
    lines += [
        "",
        "## 二、驱动因素",
        f"多空力量对比：看多美元 {bull}% vs 看空美元 {bear}%，整体倾向：**{lean}**。",
        "",
    ]
    for f in ctx["top_factors"]:
        arrow = {1: "↑ 利多美元", -1: "↓ 利多人民币", 0: "｜ 中性"}[f["direction"]]
        lines.append(f"- 【{f['category']}】{f['name']}：{arrow}（权重 {f['weight']:.2f}）—— {f['summary']}")
    lines += ["", "## 三、未来关键事件", ""]
    for e in ctx["events"]:
        lines.append(f"- {e['date']} {e['name']}（{e['importance']}影响）：{e['impact']}")

    # 新闻舆情
    agg = (ctx.get("news") or {}).get("aggregate") or {}
    headlines = (ctx.get("news") or {}).get("headlines") or []
    lines += ["", "## 四、新闻舆情（近期）", ""]
    if agg.get("count"):
        net = agg.get("net", 0.0)
        tone = "偏多人民币" if net > 0.12 else "偏空人民币" if net < -0.12 else "多空均衡"
        lines.append(
            f"近 {config.NEWS_WINDOW_HOURS} 小时汇率相关新闻 {agg['count']} 条，"
            f"净情绪 {net:+.2f}（{tone}），多 {agg.get('bull', 0)} / 空 {agg.get('bear', 0)}。"
        )
        for h in headlines:
            s = h.get("sentiment", 0)
            tag = "利多人民币" if s > 0.1 else "利空人民币" if s < -0.1 else "中性"
            lines.append(f"- [{tag}] {h['title']}（{str(h['published_at'])[:16]}）")
    else:
        lines.append("暂无可用的新闻数据（抓取未成功或样本不足）。")

    lines += [
        "",
        "## 五、财务操作建议",
        "- 高波动期采用分批结汇/购汇，摊薄时点风险；",
        "- 在预测 P25-P75 区间内分 2-3 批操作，兼顾确定性与弹性；",
        "- 使用预警功能在目标汇率触达时获得提醒，避免盯盘。",
        "",
        "> 免责声明：本报告由量化模型与规则引擎生成，仅供参考，不构成投资建议。",
    ]
    return "\n".join(lines)


def _llm_report(ctx: dict) -> str | None:
    if not config.OPENAI_API_KEY:
        return None
    # 数字注入：系统算好的关键数字显式列出，要求 LLM 只引用这些值，杜绝幻觉
    nums = "；".join(
        f"{HORIZON_LABELS.get(r['horizon'], r['horizon'])} 中位 {r['median_end']}，"
        f"80%区间 {r['p10']}–{r['p90']}，方向 {r['direction']}"
        for r in ctx["forecast"]
    )
    prompt = (
        "你是资深外汇分析师。基于以下 JSON 数据，为外贸财务人员撰写一篇 800 字以内的中文"
        "美元兑人民币展望报告，包含：核心结论、驱动因素解读、关键事件提示、结汇/购汇操作建议。"
        "语言专业但通俗，避免过度确定性表述。\n"
        "【硬性约束】1) 只允许引用下面「给定数字」中的汇率数值，严禁编造或改写任何其他汇率数字；"
        "2) 报告结论的方向必须与给定方向一致，不得自相矛盾；3) 数据口径沿用 JSON 中的来源。\n"
        f"【给定数字】{nums}\n\n" + json.dumps(ctx, ensure_ascii=False)
    )
    try:
        r = requests.post(
            f"{config.OPENAI_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            json={"model": config.OPENAI_MODEL,
                  "messages": [{"role": "user", "content": prompt}], "temperature": 0.4},
            timeout=60,
        )
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"]
        if _llm_hallucinated(text, ctx):
            return None  # 校验失败 → 回退结构化模板
        return text
    except Exception:
        return None


def _llm_hallucinated(text: str, ctx: dict) -> bool:
    """校验 LLM 输出：编造给定集合之外的 4 位小数汇率，或结论方向自相矛盾，则判为幻觉。"""
    allowed = set()
    for r in ctx["forecast"]:
        for v in (r["median_end"], r["p10"], r["p90"]):
            allowed.add(str(v))
    for v in re.findall(r"\d\.\d{4}", text):
        if v not in allowed:
            return True
    bull = ctx["factor_summary"]["bull_pct"]
    bear = ctx["factor_summary"]["bear_pct"]
    if bull > bear:
        if any(k in text for k in ("人民币升值", "人民币偏强", "美元走弱", "人民币升值压力")):
            return True
    elif bear > bull:
        if any(k in text for k in ("人民币贬值", "美元走强", "美元偏强", "人民币贬值压力")):
            return True
    return False


def generate_report(forecasts: dict, series_map: dict, market: str = "CNY") -> str:
    ctx = _collect_context(forecasts, series_map, market=market)
    text = _llm_report(ctx)
    if not text:
        text = _template_report(ctx)
    from .. import database as db
    db.save_report(str(dt.date.today())[:7], text, market=market)
    return text
