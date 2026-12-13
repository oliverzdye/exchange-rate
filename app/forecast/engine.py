"""预测引擎：ARIMA + Holt 阻尼趋势双模型融合，输出 P10-P90 置信带
借鉴 Prophet「可解释趋势拆解」思想与 Nixtla 多模型集成的工程化思路，
用 statsmodels 实现轻量版本，保证无重依赖可运行。
"""
import numpy as np
import pandas as pd
try:
    from statsmodels.tsa.arima.model import ARIMA
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    MODEL_BACKEND = "statsmodels"
except ImportError:
    ARIMA = None
    ExponentialSmoothing = None
    MODEL_BACKEND = "fallback"
from .. import config

# 回测/快速模式使用固定阶，避免重复网格搜索
# 完整网格（用于最终预测）与快速阶（用于回测）
FULL_ORDERS = [(0, 1, 1), (1, 1, 0), (1, 1, 1), (2, 1, 1), (1, 1, 2), (0, 1, 2), (2, 1, 0)]
QUICK_ORDERS = [(1, 1, 1), (2, 1, 1), (0, 1, 1)]


def _clean(series: pd.Series, max_points: int = 500) -> pd.Series:
    s = pd.Series(series, dtype=float).dropna()
    s = s[~s.index.duplicated(keep="last")].sort_index()
    # 工作日重采样并前向填充，形成规则时序
    s = s.resample("B").ffill().dropna()
    return s[-max_points:]


def _fit_arima(s: pd.Series, orders=None):
    if ARIMA is None:
        return None
    best = None
    for order in orders or [(p, 1, q) for p in range(3) for q in range(3)]:
        try:
            fit = ARIMA(s, order=order).fit()
            if best is None or fit.aic < best.aic:
                best = fit
        except Exception:
            continue
    return best


def _fit_holt(s: pd.Series):
    if ExponentialSmoothing is None:
        return None
    try:
        return ExponentialSmoothing(s, trend="add", damped_trend=True).fit()
    except Exception:
        return None


def _fused_forecast(arima, holt, steps, last, resid_std, holt_resid_std, coverage_scale=1.0):
    """融合 ARIMA/Holt 输出中位路径与 P10/P25/P75/P90 区间（按交易日步）。
    供预测引擎与回测共用，保证区间口径一致。
    coverage_scale: 区间宽度校准系数（来自回测覆盖率自适应，≈1 表示名义 80% 覆盖）。
    """
    h_arr = np.arange(1, steps + 1, dtype=float)
    preds, widths = [], []
    if arima is not None:
        fc = arima.get_forecast(steps)
        median_a = np.asarray(fc.predicted_mean, dtype=float)
        ci = np.asarray(fc.conf_int(alpha=0.10), dtype=float)
        preds.append(median_a)
        widths.append((ci[:, 1] - ci[:, 0]) / 2 / 1.645)  # 还原为1倍sigma
    if holt is not None:
        median_h = np.asarray(holt.forecast(steps), dtype=float)
        # 波动缩放采用经验指数 0.42（<0.5 的随机游走指数）：
        # 受管理汇率存在强均值回复，长期波动显著低于 √h 外推
        widths_h = holt_resid_std * h_arr ** 0.42 * (1 / np.sqrt(1 + 0.004 * h_arr))
        preds.append(median_h)
        widths.append(widths_h)

    if not preds:
        median = np.full(steps, last)
        sigma = np.full(steps, resid_std)
    else:
        median = np.mean(preds, axis=0)
        sigma = np.mean(widths, axis=0)

    # ARIMA 与 Holt 点预测的分歧加成不确定度
    if len(preds) == 2:
        sigma = sigma + 0.5 * np.abs(preds[0] - preds[1])

    # 均值回复调整：对融合 sigma 施加 70% 强度的亚线性缩放
    mr = (h_arr ** 0.42 / h_arr ** 0.5) ** 0.7
    sigma = sigma * mr

    # 区间宽度校准（覆盖率自适应，见 services.recompute_forecasts）
    sigma = sigma * coverage_scale

    p10 = median - 1.645 * sigma
    p25 = median - 0.674 * sigma
    p75 = median + 0.674 * sigma
    p90 = median + 1.645 * sigma
    return median, p10, p25, p75, p90


def forecast_market(series: pd.Series, quick: bool = False, calib: dict | None = None,
                    coverage_scale: dict | None = None, degrade: set | None = None) -> dict:
    """返回 {horizon: {last, dates, median, p10, p25, p75, p90, direction, confidence, models}}
    calib: {horizon: 校准后的方向命中率(0-1)}，来自回测（相对朴素基线的超额增益）。
    coverage_scale: {horizon: 区间宽度校准系数}，来自回测覆盖率。
    degrade: 需要降级展示的期限集合（相对基准无增益）。
    """
    s = _clean(series)
    last = float(s.iloc[-1])
    arima = _fit_arima(s, FULL_ORDERS)
    holt = _fit_holt(s)

    resid_std = float(np.std(arima.resid)) if arima is not None else 0.01
    holt_resid_std = float(np.std(s - holt.fittedvalues)) if holt is not None else resid_std

    out = {}
    for h, steps in config.HORIZONS.items():
        fidx = pd.bdate_range(start=s.index[-1] + pd.Timedelta(days=1), periods=steps)
        h_arr = np.arange(1, steps + 1, dtype=float)

        cs = (coverage_scale or {}).get(h, 1.0)
        median, p10, p25, p75, p90 = _fused_forecast(
            arima, holt, steps, last, resid_std, holt_resid_std, coverage_scale=cs)

        # 方向概率：期末中位数相对现价的正态概率
        sigma_end = float((p90[-1] - p10[-1]) / 2 / 1.645) if p90[-1] > p10[-1] else 1e-9
        z = (median[-1] - last) / max(sigma_end, 1e-9)
        p_up = float(_norm_cdf(z))
        if p_up >= 0.56:
            direction = "美元走强 / 人民币贬值"
        elif p_up <= 0.44:
            direction = "美元走弱 / 人民币升值"
        else:
            direction = "区间震荡"

        # 置信度校准：模型隐含的方向概率 与 回测方向命中率 加权融合
        # calib 已由 services 做「相对朴素基线增益」变换：无增益时≈0.5，避免单边市虚高置信度
        p_dir = max(p_up, 1 - p_up)
        hit = (calib or {}).get(h)
        if hit is not None:
            confidence = round(100 * (0.45 * p_dir + 0.55 * hit), 1)
            calibrated = True
        else:
            confidence = round(100 * p_dir, 1)
            calibrated = False

        out[h] = {
            "last": last,
            "dates": [d.strftime("%Y-%m-%d") for d in fidx],
            "median": median.round(4).tolist(),
            "p10": p10.round(4).tolist(),
            "p25": p25.round(4).tolist(),
            "p75": p75.round(4).tolist(),
            "p90": p90.round(4).tolist(),
            "end": round(float(median[-1]), 4),
            "p10_end": round(float(p10[-1]), 4),
            "p90_end": round(float(p90[-1]), 4),
            "path_min": round(float(np.min(p10)), 4),
            "path_max": round(float(np.max(p90)), 4),
            "direction": direction,
            "confidence": confidence,
            "calibrated": calibrated,
            "degraded": h in (degrade or set()) or MODEL_BACKEND == "fallback",
            "model_backend": MODEL_BACKEND,
            "p_up": round(p_up, 3),
            "p_dir": round(p_dir, 3),
            "models": {
                "arima": round(float(preds_end(arima, steps)), 4) if arima is not None else None,
                "holt": round(float(holt.forecast(steps).iloc[-1]), 4) if holt is not None else None,
            },
        }
    return out


def preds_end(arima, steps):
    if arima is None:
        return None
    return arima.get_forecast(steps).predicted_mean.iloc[-1]


def _norm_cdf(x: float) -> float:
    from math import erf, sqrt
    return 0.5 * (1 + erf(x / sqrt(2)))
