"""服务编排层：数据加载、预测缓存、后台调度"""
import datetime as dt
from statistics import NormalDist
import threading
import time
import pandas as pd
from . import config
from . import database as db
from .data import fetcher
from .forecast.engine import forecast_market
from .forecast.backtest import run_backtest
from .analysis.factors import analyze
from .analysis.calendar import upcoming_events
from .analysis import alerts as alerts_svc
from .news import service as news_svc

_series: dict[str, pd.Series] = {}
_cnh_spot: tuple[float, str] | None = None
_forecasts: dict[str, dict] = {}
_forecast_day: str = ""
_backtest_cache: dict[str, tuple[tuple[str, int], dict]] = {}
_last_sources: dict = {}
_data_version = 0           # 每次成功抓数 +1，用作预测/回测缓存失效标记
_forecast_version = -1
_forecast_ready_version = -1  # 已完成重算的版本（区别于"开始重算"标记）
_lock = threading.RLock()  # 可重入锁：refresh_data 会被 ensure_ready 嵌套调用
_fetch_lock = threading.Lock()  # 串行化实际抓取，避免多线程重复请求外部源
_refresh_busy = False       # 手动刷新是否已在后台进行中
_refresh_busy_lock = threading.Lock()
_forecast_busy = False      # 预测重算较重，串行且去重
_forecast_busy_lock = threading.Lock()
_forecast_done = threading.Event()
_refresh_status: dict = {
    "last_start_at": "", "last_success_at": "", "last_error": "",
    "consecutive_failures": 0, "cycles": 0, "failures": 0,
    "last_duration_sec": 0.0, "scheduler_last_run_at": "", "latest_dates": {},
}


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _log(tag: str, msg: str):
    print(f"[{_now()}] [{tag}] {msg}", flush=True)


def refresh_data(force: bool = False) -> dict:
    """抓取数据 + 刷新状态；成功则递增数据版本，失败记录错误并向上抛出。
    force=True 供定时/手动刷新使用；请求侧兜底调用在数据新鲜时直接跳过。"""
    global _data_version
    t0 = time.time()
    with _fetch_lock:
        if not force and _series and not _is_stale():
            return get_sources()
        _refresh_status["last_start_at"] = _now()
        try:
            sources = _refresh_data_inner()
            _data_version += 1
            _refresh_status.update(
                last_success_at=_now(), last_error="", consecutive_failures=0,
                cycles=_refresh_status["cycles"] + 1,
                last_duration_sec=round(time.time() - t0, 2),
            )
            _log("data", f"refresh ok v{_data_version} sources={sources} "
                         f"latest={_refresh_status['latest_dates']}")
            return sources
        except Exception as e:
            _refresh_status.update(
                last_error=f"{type(e).__name__}: {e}",
                consecutive_failures=_refresh_status["consecutive_failures"] + 1,
                failures=_refresh_status["failures"] + 1,
                last_duration_sec=round(time.time() - t0, 2),
            )
            _log("data", f"refresh FAILED: {type(e).__name__}: {e}")
            raise


def _append_live_point(market: str, s: pd.Series) -> pd.Series:
    """主源滞后时用新浪实时点补上今天；只追加更新的日期，不覆盖已有交易日收盘价。"""
    last_day = s.index[-1].date()
    if last_day >= dt.date.today():
        return s
    spot = fetcher.fetch_sina_spot(fetcher.SINA_SPOT_SYMBOL.get(market, ""))
    if not spot:
        return s
    val, date_str = spot
    try:
        day = pd.to_datetime(date_str)
    except Exception:
        return s
    if day.date() <= last_day or day.date() > dt.date.today():
        return s
    out = pd.concat([s, pd.Series([float(val)], index=[day])]).sort_index()
    out.attrs = dict(s.attrs)
    return out


def _refresh_data_inner() -> dict:
    """更新历史。离岸实时点单独保存，避免进入历史图和模型。"""
    global _series, _last_sources, _cnh_spot
    got = fetcher.fetch_all()
    cnh_spot = fetcher.fetch_sina_spot(fetcher.SINA_SPOT_SYMBOL["CNH"])
    rows = []
    sources = {}
    for market, s in got.items():
        if market in ("CNH", "DXY"):
            if s is not None:
                rows.extend((day.strftime("%Y-%m-%d"), market, float(rate), s.attrs["source"])
                            for day, rate in s.dropna().items())
                sources[market] = s.attrs["source"]
            elif _load_series(market) is not None:
                sources[market] = "db-cache"
            else:
                sources[market] = "sina-spot" if market == "CNH" and cnh_spot else "unavailable"
            continue

        src = None
        if s is None or len(s.dropna()) < config.MIN_FORECAST_POINTS:
            s = _load_series(market)
            if s is not None and len(s) >= config.MIN_FORECAST_POINTS:
                src = "db-cache"
            else:
                s = fetcher.demo_seed(market)
                src = "demo-seed"
        if src != "demo-seed":
            s = _append_live_point(market, s)
            db.clear_demo(market)
        src = src or s.attrs.get("source", "live")
        sources[market] = src
        rows.extend((day.strftime("%Y-%m-%d"), market, float(rate), src)
                    for day, rate in s.dropna().items())
    db.upsert_rates(rows)
    with _lock:
        _cnh_spot = cnh_spot
        _last_sources = sources
        _series = {m: series for m in config.MARKETS if (series := _load_series(m)) is not None}
        _refresh_status["latest_dates"] = {
            m: s.index[-1].date().isoformat() for m, s in _series.items()
        }
        if cnh_spot:
            dates = _refresh_status["latest_dates"]
            dates["CNH"] = max(dates.get("CNH", ""), cnh_spot[1])

    # 顺带尝试补充中行现汇买入价（非关键数据，失败忽略）
    boc = fetcher.fetch_boc_spot()
    if boc is not None:
        db.upsert_rates([(d.strftime("%Y-%m-%d"), "BOC_SPOT", float(r), "boc.cn")
                         for d, r in boc.items()])
    return sources


def get_sources() -> dict:
    return dict(_last_sources)


def get_health() -> dict:
    return fetcher.health_report()


def _load_series(market: str) -> pd.Series | None:
    # 旧缓存可能已经把推算数据重新标成 db-cache，按可信来源读取。
    source = config.MARKETS.get(market, {}).get("history_source")
    rows = db.query_rates(market, source=source)
    if not rows:
        return None
    s = pd.Series({r["date"]: r["rate"] for r in rows}, dtype=float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _is_stale() -> bool:
    """距上次成功抓数超过阈值（或从未成功）即视为陈旧。"""
    last = _refresh_status.get("last_success_at")
    if not last:
        return True
    try:
        age_h = (dt.datetime.now() - dt.datetime.fromisoformat(last)).total_seconds() / 3600
    except Exception:
        return True
    return age_h > config.DATA_MAX_AGE_HOURS


def refresh_status() -> dict:
    """数据刷新状态快照（供监控接口 / 日志使用）。"""
    st = dict(_refresh_status)
    latest = list(st.get("latest_dates", {}).values())
    latest_date = max(latest) if latest else ""
    st.update({
        "data_version": _data_version,
        "forecast_version": _forecast_version,
        "forecast_ready": _forecast_ready_version == _data_version,
        "forecast_day": _forecast_day,
        "latest_data_date": latest_date,
        "lag_days": (dt.date.today() - dt.date.fromisoformat(latest_date)).days if latest_date else None,
        "stale": _is_stale(),
        "sources": dict(_last_sources),
        "source_health": fetcher.health_report(),
    })
    return st


def ensure_ready() -> dict:
    """接口请求前兜底：数据陈旧时同步补刷，预测与回测按数据版本失效重算。"""
    global _forecast_day
    if not _series or _is_stale():
        refresh_data()
    if (_forecast_day != str(dt.date.today()) or _forecast_ready_version != _data_version
            or not _forecasts):
        recompute_forecasts()
        # 重算可能由调度线程执行中；等待其完成，避免接口返回空/旧预测
        if _forecast_ready_version != _data_version:
            _forecast_done.wait(timeout=120)
    return {"ok": True}


def _coverage_scale_factor(cov_pct: float) -> float:
    """按正态近似将区间宽度调整至 80% 目标覆盖率，限制极端调整。"""
    norm = NormalDist()
    cov = max(0.01, min(0.99, cov_pct / 100))
    z_target = norm.inv_cdf(0.9)
    z_actual = norm.inv_cdf(0.5 + cov / 2)
    return max(0.5, min(1.5, z_target / z_actual))


def recompute_forecasts() -> None:
    """重算预测（含回测校准），并发请求只执行一次。"""
    global _forecast_busy
    with _forecast_busy_lock:
        if _forecast_busy:
            return
        _forecast_busy = True
        _forecast_done.clear()
    try:
        _recompute_forecasts_locked()
    finally:
        with _forecast_busy_lock:
            _forecast_busy = False
            _forecast_done.set()


def _recompute_forecasts_locked() -> None:
    global _forecasts, _forecast_day, _forecast_version, _forecast_ready_version
    with _lock:
        _forecast_day = str(dt.date.today())
        _forecast_version = _data_version
        forecasts = {}
        for m in ("CNY", "CNH"):
            series = _series.get(m)
            if series is None or len(series) < config.MIN_FORECAST_POINTS:
                continue
            calib, coverage_scale, degrade = _forecast_calibration(m)
            forecasts[m] = forecast_market(
                series, calib=calib, coverage_scale=coverage_scale, degrade=degrade,
            )
        for m, payload in forecasts.items():
            db.save_predictions(m, payload, source=config.MARKETS[m].get("history_source"))
        _forecasts = forecasts
        _forecast_ready_version = _data_version
        _log("forecast", f"recomputed v{_forecast_version} markets={list(_forecasts)}")


def _forecast_calibration(market: str) -> tuple[dict, dict, set]:
    calib = {}
    coverage_scale = {}
    degrade = set()
    try:
        for horizon, metrics in _get_backtest_locked(market).get("stats", {}).items():
            hit_rate = metrics["direction_hit_rate"]
            naive = metrics.get("naive_hit_rate")
            if naive is None:
                calib[horizon] = hit_rate / 100
            else:
                # 回测命中率保留一位小数，按百分点比较阈值。
                gain = round(hit_rate - naive, 1)
                calib[horizon] = max(0.35, min(0.90, 0.50 + gain / 100))
                if gain <= 2:
                    degrade.add(horizon)
            coverage = metrics.get("coverage_pct")
            if coverage is not None:
                coverage_scale[horizon] = _coverage_scale_factor(coverage)
    except Exception as exc:
        _log("forecast", f"{market} calib unavailable: {exc}")
        return {}, {}, set()
    return calib, coverage_scale, degrade


def get_series(market: str, days: int | None = None) -> pd.Series | None:
    ensure_ready()
    return _load_series(market)


def get_forecasts(market: str) -> dict:
    ensure_ready()
    return _forecasts.get(market, {})


def get_factors() -> dict:
    ensure_ready()
    return analyze(_series, forecasts=_forecasts)


def get_events(months: int = 6) -> list:
    return upcoming_events(months)


# ---------- 新闻 ----------
def get_news(limit: int | None = None, hours: int | None = None,
             page: int | None = None, page_size: int = 8) -> dict:
    """新闻列表（支持分页）+ 聚合情绪 + 健康状态"""
    return news_svc.get_news(limit=limit, hours=hours, page=page, page_size=page_size)


def refresh_news_async() -> dict:
    """异步触发新闻抓取，立即返回"""
    return news_svc.refresh_news_async()


def latest_news_signal() -> dict:
    """仅返回聚合情绪信号（供因素引擎使用）"""
    return news_svc.latest_signal()


def refresh_async() -> dict:
    """异步触发「抓数 + 重算预测」，立即返回当前来源快照。
    同步重算（尤其回测/ARIMA 拟合）在 1 核容器上会超过网关超时，改为后台执行。"""
    global _refresh_busy
    with _refresh_busy_lock:
        if _refresh_busy:
            return {"ok": True, "sources": get_sources(),
                    "refreshing": True, "already_running": True}
        _refresh_busy = True

    def _job():
        global _refresh_busy
        try:
            refresh_data(force=True)
            recompute_forecasts()
        except Exception as e:
            _log("refresh", f"async refresh failed: {e}")
        finally:
            with _refresh_busy_lock:
                _refresh_busy = False

    threading.Thread(target=_job, daemon=True, name="fx-refresh").start()
    return {"ok": True, "sources": get_sources(), "refreshing": True}


def get_backtest(market: str = "CNY") -> dict:
    """回测缓存按「日期 + 数据版本」失效，抓数后不会继续用旧序列的结果。"""
    if _is_stale():
        refresh_data()
    with _lock:
        return _get_backtest_locked(market)


def _get_backtest_locked(market: str) -> dict:
    key = (str(dt.date.today()), _data_version)
    cached = _backtest_cache.get(market)
    if cached is not None and cached[0] == key:
        return cached[1]
    series = _series.get(market)
    if market == "CNH" and (series is None or len(series) < config.MIN_BACKTEST_POINTS):
        result = {"error": "真实离岸历史数据不足，无法回测"}
    elif series is None:
        result = {"error": "历史数据不足，无法回测"}
    else:
        result = run_backtest(series)
    _backtest_cache[market] = (key, result)
    return result


def get_latest_rates() -> dict[str, float]:
    ensure_ready()
    out = {}
    for m, s in _series.items():
        out[m] = round(float(s.iloc[-1]), 4)
    history = _series.get("CNH")
    spot = _cnh_spot
    if spot and (history is None or spot[1] >= history.index[-1].date().isoformat()):
        out["CNH"] = round(spot[0], 4)
    return out


def check_alerts_now() -> list[dict]:
    return alerts_svc.check_alerts(get_latest_rates())


def scheduler_loop():
    """后台线程：启动即刷新，之后每 DATA_REFRESH_INTERVAL_SEC 刷新并重算预测；
    失败时缩短到 DATA_RETRY_SEC 重试；每日更新宏观数据。"""
    last_macro_day = ""
    while True:
        _refresh_status["scheduler_last_run_at"] = _now()
        try:
            refresh_data(force=True)
            recompute_forecasts()
            st = refresh_status()
            _log("scheduler", f"refresh ok data_v={st['data_version']} "
                              f"latest={st['latest_data_date']} lag={st['lag_days']}d")
            today = str(dt.date.today())
            if today != last_macro_day:
                from .data.macro_update import update_macro
                rpt = update_macro()
                changed = [k for k, v in rpt.items() if isinstance(v, dict) and v.get("changed")]
                _log("scheduler", f"macro updated: {changed}" if changed else "macro unchanged")
                last_macro_day = today
        except Exception as e:
            _log("scheduler", f"refresh FAILED: {type(e).__name__}: {e}; retry in "
                              f"{config.DATA_RETRY_SEC}s")
        interval = (config.DATA_RETRY_SEC if _refresh_status["consecutive_failures"]
                    else config.DATA_REFRESH_INTERVAL_SEC)
        time.sleep(interval)


def start_scheduler():
    t = threading.Thread(target=scheduler_loop, daemon=True, name="fx-scheduler")
    t.start()
    _log("scheduler", f"started, interval={config.DATA_REFRESH_INTERVAL_SEC}s")


def news_scheduler_loop():
    """后台线程：按 NEWS_INTERVAL_SEC（默认 1 小时）抓取新浪财经汇率新闻。
    启动即先抓一次，再进入周期循环；行情刷新与新闻刷新频率解耦。"""
    import time
    while True:
        try:
            rpt = news_svc.refresh_news()
            if rpt.get("ok"):
                print(f"[news] refreshed: fetched={rpt.get('fetched')} inserted={rpt.get('inserted')}")
            else:
                print(f"[news] refresh failed: {rpt.get('error')}")
        except Exception as e:
            print(f"[news] scheduler error: {e}")
        time.sleep(max(config.NEWS_INTERVAL_SEC, 300))


def start_news_scheduler():
    if not config.NEWS_ENABLED:
        print("[news] disabled by NEWS_ENABLED=0")
        return
    t = threading.Thread(target=news_scheduler_loop, daemon=True, name="fx-news-scheduler")
    t.start()
