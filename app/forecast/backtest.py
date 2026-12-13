"""回测：周度滚动 walk-forward，验证模型历史准确性
每个周末（当周最后一个交易日）作为锚点，用当时可得数据拟合一次模型，预测各期限对比实际值。
锚点按周聚合，统计指标（MAE/RMSE/命中率/区间覆盖率）均基于周度锚点样本。
锚点区间覆盖约 4 年（双向市场，含升/贬值波段），避免单边样本虚化方向命中率；
同时计算两个对照基准：朴素基线（跟随前 20 日动量，方向判别）与随机游走（点预测与区间，Meese-Rogoff 基线）。
"""
import numpy as np
import pandas as pd
from .engine import _clean, _fit_arima, _fit_holt, _fused_forecast, QUICK_ORDERS
from .. import config


def run_backtest(series: pd.Series, horizons=None, n_anchors: int = 208) -> dict:
    if horizons is None:
        horizons = tuple(config.HORIZONS)
    s = _clean(series, max_points=1300)
    if len(s) < config.MIN_BACKTEST_POINTS:
        return {"error": "历史数据不足，无法回测"}

    # 随机游走基准：日收益标准差（用于 rw 区间 = last ± z·σ·√h）
    daily_std = float(s.pct_change().dropna().std())

    # 锚点：每周最后一个交易日
    week_end = s.groupby(s.index.to_period("W")).tail(1).index
    anchors = week_end[-n_anchors:]

    results = {h: [] for h in horizons}
    for anchor in anchors:
        hist = s.loc[:anchor]
        last_val = float(hist.iloc[-1])
        # 朴素基线方向：跟随锚点前 20 个交易日的动量（作为模型方向判别的对照）
        naive_up = (last_val > float(hist.iloc[-21])) if len(hist) >= 21 else None
        try:
            # 每个锚点只拟合一次，供所有期限复用
            arima = _fit_arima(hist, QUICK_ORDERS)
            holt = _fit_holt(hist)
        except Exception:
            continue
        resid_std = float(np.std(arima.resid)) if arima is not None else 0.01
        holt_resid_std = float(np.std(hist - holt.fittedvalues)) if holt is not None else resid_std
        for h in horizons:
            steps = config.HORIZONS[h]
            pos = s.index.get_loc(anchor) + steps
            if pos >= len(s):
                continue
            try:
                median, p10, p25, p75, p90 = _fused_forecast(
                    arima, holt, steps, last_val, resid_std, holt_resid_std)
                predicted = float(median[-1])
                p10_end = float(p10[-1])
                p90_end = float(p90[-1])
                actual = float(s.iloc[pos])
                actual_up = actual > last_val
                covered = p10_end <= actual <= p90_end
                # 随机游走：点预测 = 锚点现价；区间 = last ± 1.645·σ·√h
                rw_sigma = daily_std * np.sqrt(steps)
                rw_p10 = last_val - 1.645 * rw_sigma
                rw_p90 = last_val + 1.645 * rw_sigma
                results[h].append({
                    "anchor": anchor.strftime("%Y-%m-%d"),
                    "actual_date": s.index[pos].strftime("%Y-%m-%d"),
                    "predicted": round(predicted, 4),
                    "actual": round(actual, 4),
                    "rate_change": round(actual - last_val, 4),
                    "p10_end": round(p10_end, 4),
                    "p90_end": round(p90_end, 4),
                    "direction_hit": (predicted > last_val) == actual_up,
                    "naive_hit": (naive_up == actual_up) if naive_up is not None else None,
                    "covered": covered,
                    "rw_err": abs(last_val - actual),
                    "rw_covered": bool(rw_p10 <= actual <= rw_p90),
                    "abs_err": round(abs(predicted - actual), 4),
                })
            except Exception:
                continue

    stats = {}
    detail = {}
    for h, rows in results.items():
        if not rows:
            continue
        errs = [r["abs_err"] for r in rows]
        actuals = [r["actual"] for r in rows]
        rw_errs = [r["rw_err"] for r in rows]
        naive_hits = [r["naive_hit"] for r in rows if r["naive_hit"] is not None]
        stats[h] = {
            "n": len(rows),
            "mae": round(float(np.mean(errs)), 4),
            "rmse": round(float(np.sqrt(np.mean(np.square(errs)))), 4),
            "direction_hit_rate": round(100 * sum(r["direction_hit"] for r in rows) / len(rows), 1),
            "settle_better_pct": round(100 * sum(r["rate_change"] > 0 for r in rows) / len(rows), 1),
            "buy_better_pct": round(100 * sum(r["rate_change"] < 0 for r in rows) / len(rows), 1),
            "naive_hit_rate": round(100 * sum(naive_hits) / len(naive_hits), 1) if naive_hits else None,
            "coverage_pct": round(100 * sum(r["covered"] for r in rows) / len(rows), 1),
            "rw_mae": round(float(np.mean(rw_errs)), 4),
            "rw_coverage_pct": round(100 * sum(r["rw_covered"] for r in rows) / len(rows), 1),
            "mape_pct": round(100 * float(np.mean(errs)) / float(np.mean(actuals)), 2),
        }
        detail[h] = rows
    return {"stats": stats, "detail": detail}
