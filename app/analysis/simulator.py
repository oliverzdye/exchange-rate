"""结汇/购汇模拟器：对比「现在交易」与「预测区间内交易」的预期结果"""
import numpy as np

HORIZON_LABELS = {"1W": "1周", "2W": "2周", "4W": "4周", "8W": "8周", "13W": "13周", "26W": "26周"}


def simulate(amount_usd: float, action: str, horizon: str, current: float, fc: dict,
             budget_rate: float | None = None) -> dict:
    """action: settle(结汇=卖美元收人民币) / buy(购汇=买美元付人民币)
    fc: 单个期限的预测结果；budget_rate: 财务预算汇率（用于对比相对预算的差额）"""
    end = fc["end"]
    p10, p90 = fc["p10_end"], fc["p90_end"]
    # p_end 分布近似 N(end, (p90-p10)/2/1.645)
    sigma = (p90 - p10) / 2 / 1.645
    p_better = None  # 未来汇率优于当前的概率（按方向定义）
    if action == "settle":
        # 结汇希望汇率越高越好（美元换更多人民币）
        z = (end - current) / max(sigma, 1e-9)
        from math import erf, sqrt
        p_better = 0.5 * (1 + erf(z / sqrt(2)))  # P(未来汇率 > 当前)
        now_cny = amount_usd * current
        expect_cny = amount_usd * end
        best_cny = amount_usd * p90
        worst_cny = amount_usd * p10
    else:
        # 购汇希望汇率越低越好
        z = (current - end) / max(sigma, 1e-9)
        from math import erf, sqrt
        p_better = 0.5 * (1 + erf(z / sqrt(2)))
        now_cny = amount_usd * current
        expect_cny = amount_usd * end
        best_cny = amount_usd * p10
        worst_cny = amount_usd * p90

    h_label = HORIZON_LABELS.get(horizon, horizon)
    gain = expect_cny - now_cny
    if action == "settle":
        advice = (
            f"按预测中位数，等待至 {h_label}期末结汇预计比现在{'多收' if gain>=0 else '少收'} "
            f"{abs(gain):,.0f} 元人民币；有 {p_better*100:.0f}% 的概率优于当前汇率。"
        )
    else:
        advice = (
            f"按预测中位数，等待至 {h_label}期末购汇预计比现在{'省' if gain<0 else '多付'} "
            f"{abs(gain):,.0f} 元人民币；有 {p_better*100:.0f}% 的概率优于当前汇率。"
        )
    advice += " 建议结合预警功能分批操作，避免一次性押注单点汇率。"
    budget_value = amount_usd * budget_rate if budget_rate else None
    diff_vs_budget = (expect_cny - budget_value) if budget_value is not None else None
    return {
        "amount_usd": amount_usd,
        "action": action,
        "horizon": horizon,
        "direction": fc.get("direction", ""),
        "current": current,
        "end_median": end,
        "p10_end": p10,
        "p90_end": p90,
        "prob_better_than_now": round(p_better * 100, 1),
        "now_value": round(now_cny, 2),
        "expected_value": round(expect_cny, 2),
        "best_case": round(best_cny, 2),
        "worst_case": round(worst_cny, 2),
        "budget_rate": budget_rate,
        "budget_value": round(budget_value, 2) if budget_value is not None else None,
        "diff_vs_budget": round(diff_vs_budget, 2) if diff_vs_budget is not None else None,
        "advice": advice,
    }
