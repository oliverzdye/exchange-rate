"""REST API 路由"""
from fastapi import APIRouter, HTTPException, Query
from .. import config, services, database as db
from ..analysis.simulator import simulate
from ..analysis.report import generate_report
from ..analysis import alerts as alerts_svc

router = APIRouter(prefix="/api")
VALID_MARKETS = {"CNY", "CNH"}


def _validate_market(market: str, include_dxy: bool = False) -> str:
    allowed = VALID_MARKETS | ({"DXY"} if include_dxy else set())
    if market not in allowed:
        raise HTTPException(400, f"market must be one of {', '.join(sorted(allowed))}")
    return market


def _validate_horizon(horizon: str) -> str:
    if horizon not in config.HORIZONS:
        raise HTTPException(400, f"horizon must be one of {', '.join(config.HORIZONS)}")
    return horizon


@router.get("/health")
def health():
    services.ensure_ready()
    return {"ok": True, "sources": services.get_sources(),
            "source_health": services.get_health(),
            "data_status": services.refresh_status()}


@router.get("/data-status")
def data_status():
    """数据刷新监控：最近成功时间、最新行情日期、连续失败次数、各源健康度。"""
    return services.refresh_status()


@router.get("/overview")
def overview():
    services.ensure_ready()
    rates = services.get_latest_rates()
    out = {"rates": rates, "sources": services.get_sources(),
           "source_health": services.get_health(),
           "data_status": services.refresh_status(),
           "alerts_fired": services.check_alerts_now()}
    boc = db.query_rates("BOC_SPOT", 1)
    if boc:
        out["boc_spot"] = boc[-1]["rate"]
    if "CNY" in rates and "CNH" in rates:
        out["spread_cnh_cny"] = round(rates["CNH"] - rates["CNY"], 4)
    out["forecast_cards"] = {
        m: _forecast_cards(m)
        for m in ("CNY", "CNH")
    }
    return out


def _forecast_cards(market: str) -> dict:
    """组装总览预测卡片数据（含降级标记与较上期变化）"""
    prev = db.prev_predictions(market)
    return {
        h: {
            "direction": d["direction"], "confidence": d["confidence"],
            "calibrated": d.get("calibrated", False),
            "degraded": d.get("degraded", False),
            "p_up": d.get("p_up"),
            "model_backend": d.get("model_backend", "statsmodels"),
            "end": d["end"], "p10_end": d["p10_end"], "p90_end": d["p90_end"],
            "path_min": d.get("path_min"), "path_max": d.get("path_max"),
            "prev_end": prev.get(h, {}).get("median"),
        }
        for h, d in services.get_forecasts(market).items()
    }


@router.get("/history")
def history(market: str = Query("CNY"), days: int = Query(365, ge=1, le=1300)):
    _validate_market(market, include_dxy=True)
    s = services.get_series(market)
    if s is None:
        if market in ("CNH", "DXY"):
            return {"market": market, "dates": [], "values": []}
        raise HTTPException(404, "no data")
    s = s.dropna().iloc[-days:]
    return {"market": market, "dates": [d.strftime("%Y-%m-%d") for d in s.index],
            "values": s.round(4).tolist()}


@router.get("/forecast")
def forecast(market: str = Query("CNY"), horizon: str = Query("4W"),
             history_days: int = Query(180, ge=30, le=1300)):
    _validate_market(market)
    _validate_horizon(horizon)
    fc = services.get_forecasts(market)
    if horizon not in fc:
        raise HTTPException(404, "真实离岸历史数据不足，无法预测" if market == "CNH" else "预测暂不可用")
    s = services.get_series(market)
    s = s.dropna().iloc[-history_days:]
    d = fc[horizon]
    prev = db.prev_predictions(market)
    rw = {"last": d["last"]}  # 随机游走基准：未来恒等于当前价
    return {"market": market, "horizon": horizon,
            "history": {"dates": [x.strftime("%Y-%m-%d") for x in s.index],
                        "values": s.round(4).tolist()},
            "prev_end": prev.get(horizon, {}).get("median"),
            "source": services.get_sources().get(market, "unknown"),
            "rw": rw,
            **d}


@router.get("/factors")
def factors():
    return services.get_factors()


@router.get("/calendar")
def calendar(months: int = Query(6, ge=1, le=12)):
    return {"events": services.get_events(months)}


@router.get("/backtest")
def backtest(market: str = "CNY"):
    _validate_market(market)
    return services.get_backtest(market)


@router.get("/simulate")
def simulate_api(amount: float = Query(100000, gt=0), action: str = Query("settle"),
                 horizon: str = Query("4W"), market: str = Query("CNY"),
                 budget: float = Query(None, gt=0)):
    if action not in ("settle", "buy"):
        raise HTTPException(400, "action must be settle|buy")
    _validate_market(market)
    _validate_horizon(horizon)
    fc = services.get_forecasts(market)
    if horizon not in fc:
        raise HTTPException(404, "真实离岸历史数据不足，无法模拟" if market == "CNH" else "预测暂不可用")
    cur = services.get_latest_rates()[market]
    return simulate(amount, action, horizon, cur, fc[horizon], budget_rate=budget)


@router.get("/report")
def report(market: str = Query("CNY")):
    _validate_market(market)
    services.ensure_ready()
    rep = db.latest_report(market)
    if rep is None:
        generate_report(services._forecasts, services._series, market=market)
        rep = db.latest_report(market)
    if rep is None:
        raise HTTPException(503, "report unavailable")
    return {"month": rep["month"], "created_at": rep["created_at"], "content": rep["content"]}


@router.post("/report/refresh")
def report_refresh(market: str = Query("CNY")):
    _validate_market(market)
    services.ensure_ready()
    generate_report(services._forecasts, services._series, market=market)
    rep = db.latest_report(market)
    if rep is None:
        raise HTTPException(503, "report unavailable")
    return {"month": rep["month"], "created_at": rep["created_at"], "content": rep["content"]}


# ---------- 预警 ----------
@router.get("/alerts")
def alerts_list(active_only: bool = False):
    return {"alerts": db.list_alerts(active_only)}


@router.post("/alerts")
def alerts_add(market: str = Query("CNY"), op: str = Query("above"),
               threshold: float = Query(..., gt=0), note: str = Query("")):
    _validate_market(market)
    if op not in ("above", "below"):
        raise HTTPException(400, "op must be above|below")
    db.add_alert(market, op, threshold, note)
    return {"ok": True}


@router.delete("/alerts/{alert_id}")
def alerts_delete(alert_id: int):
    db.delete_alert(alert_id)
    return {"ok": True}


@router.get("/alerts/check")
def alerts_check():
    return {"fired": services.check_alerts_now()}


@router.post("/refresh")
def refresh():
    return services.refresh_async()


@router.get("/news")
def news(page: int = Query(1, ge=1), page_size: int = Query(8, ge=1, le=50),
         hours: int | None = Query(None, ge=1, le=720)):
    """新闻列表（分页，默认每页 8 条）+ 聚合情绪（供前端新闻卡片使用）"""
    return services.get_news(page=page, page_size=page_size, hours=hours)


@router.post("/news/refresh")
def news_refresh():
    """异步触发新闻抓取，立即返回"""
    return services.refresh_news_async()


@router.post("/macro/update")
def macro_update():
    """手动触发宏观数据更新（FRED）"""
    from ..data.macro_update import update_macro
    return {"ok": True, "report": update_macro()}
