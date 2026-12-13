"""事件日历：未来 6 个月关键宏观事件（预计日期），标注影响方向与重要度"""
import calendar as _cal
import datetime as dt


def _month_end(year: int, month: int) -> int:
    return _cal.monthrange(year, month)[1]


def _first_friday(year: int, month: int) -> int:
    d = dt.date(year, month, 1)
    return 1 + (4 - d.weekday()) % 7


# 每类事件的「盯盘要点」：看什么数字、超预期往哪个方向走
WATCH = {
    "美联储议息会议 (FOMC)": "盯三点阵图与声明措辞：点阵图下修（比预期多降息）→ 利多人民币；声明删除'通胀仍有上行风险'措辞亦是转鸽信号。决议公布后 30 分钟内波动最大，次日常出现'卖事实'回撤。",
    "中国 LPR 报价": "重点看是否非对称下调（5年期降幅大于1年期）：非对称下调=稳地产信号，对人民币中性偏空；对称或不动=政策观望，无增量信息。",
    "中国 CPI/PPI 发布": "PPI 比 CPI 更值得盯：PPI 同比降幅收窄=工业品需求修复=企业盈利与结汇能力改善，利多人民币；CPI 单月波动噪音大。",
    "美国 CPI 发布": "盯核心CPI环比（而非同比）：环比连续 3 个月 ≥0.3% 会打碎降息路径，利多美元；低于 0.2% 则强化宽松交易。同比受基数干扰，环比更干净。",
    "美国非农就业 (NFP)": "盯两个数字的'背离组合'：非农新增 + 失业率。新增强+失业率升=劳动力参与率回升（中性）；新增弱+失业率稳=温和降温（利多人民币）；新增大幅弱于 15 万=衰退交易启动（美元先跌后涨，勿线性外推）。",
    "中国进出口贸易数据": "盯出口的'量价拆分'与对美份额变化：出口量增价稳=真实需求；以价换量=顺差质量下降。对美出口份额单月下滑 2pct 以上是产业链转移加速信号，中期利空人民币。",
    "中国官方 PMI": "盯新出口订单分项而非总量：总量≥50 但新出口订单<48 的组合对结汇供给贡献有限；连续两月双升才构成趋势证据。",
}


# FOMC 已公布会议日（首日）；2027 年后为按 ~6.5 周节奏的估计
FOMC_KNOWN = [
    "2026-12-08", "2027-01-26", "2027-03-16", "2027-04-27",
    "2027-06-15", "2027-07-27", "2027-09-14", "2027-10-26", "2027-12-07",
]


def upcoming_events(months: int = 6) -> list[dict]:
    today = dt.date.today()
    end = today + dt.timedelta(days=months * 31)
    events = []

    def add(date: dt.date, name: str, category: str, importance: str, impact: str, note: str):
        if today <= date <= end:
            events.append(dict(date=date.isoformat(), name=name, category=category,
                               importance=importance, impact=impact, note=note,
                               days_until=(date - today).days,
                               watch=WATCH.get(name, "")))

    # FOMC 议息
    for s in FOMC_KNOWN:
        d = dt.date.fromisoformat(s)
        add(d, "美联储议息会议 (FOMC)", "货币政策", "高",
            "决议与点阵图直接影响美元利率路径与美元指数",
            "决议公布当日人民币波动通常放大，结汇/购汇建议避开决议前夜")

    # 每月固定事件（预计日期）
    m = today.replace(day=1)
    for _ in range(months + 1):
        y, mo = m.year, m.month
        add(m.replace(day=20), "中国 LPR 报价", "货币政策", "中",
            "LPR 调整反映国内货币政策取向，影响中美利差", "每月20日（节假日顺延）")
        add(m.replace(day=9), "中国 CPI/PPI 发布", "宏观经济", "中",
            "通胀数据影响央行宽松空间与人民币资产吸引力", "预计每月9日左右")
        add(m.replace(day=13), "美国 CPI 发布", "宏观经济", "高",
            "通胀超预期将强化/弱化美联储降息预期，显著影响美元", "预计每月中旬（约13日）")
        add(m.replace(day=_first_friday(y, mo)), "美国非农就业 (NFP)", "宏观经济", "高",
            "就业强劲支撑美元，反之利多人民币", "每月首个周五")
        add(m.replace(day=7), "中国进出口贸易数据", "贸易", "中",
            "顺差变化影响结汇供给，关系人民币供需", "海关总署，预计每月7日左右")
        add(m.replace(day=_month_end(y, mo)), "中国官方 PMI", "宏观经济", "中",
            "制造业景气度先行指标", "每月最后一天")
        nxt = (m + dt.timedelta(days=32)).replace(day=1)
        m = nxt

    events.sort(key=lambda e: e["date"])
    return events
