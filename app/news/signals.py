"""新闻信号抽取：关键词规则引擎 → 情绪 / 影响强度 / 影响期限 / 分类（完全可解释）

设计原则与现有 factors.py 保持一致：
- 只用规则与词典，不依赖外部 LLM，保证可复现、可解释；
- 每条信号都保留命中的关键词（reason），便于前端展示"为什么这么判断"；
- 方向约定：sentiment 表示「对人民币」的方向，+1 利多人民币（升值），-1 利空人民币（贬值）。
"""
import re
import datetime as dt

# 对人民币利多 / 利空词典：(关键词, 权重)
BULLISH_CNY = [
    ("人民币升值", 0.55), ("人民币走强", 0.55), ("人民币反弹", 0.35),
    ("人民币企稳", 0.40), ("稳汇率", 0.35), ("逆周期因子", 0.40),
    ("下调外汇存款准备金率", 0.75), ("下调存款准备金率", 0.55), ("降准", 0.45),
    ("经济企稳", 0.25), ("顺差扩大", 0.30), ("外资流入", 0.30),
    ("增持人民币", 0.35), ("人民币资产", 0.15), ("结汇需求", 0.25),
    ("跨境资本流入", 0.35), ("中间价上调", 0.30),
]
BEARISH_CNY = [
    ("人民币贬值", 0.55), ("人民币走弱", 0.55), ("人民币承压", 0.45),
    ("贬值预期", 0.40), ("资本外流", 0.40), ("跨境资本流出", 0.40),
    ("上调外汇存款准备金率", 0.75), ("上调存款准备金率", 0.55),
    ("美元走强", 0.40), ("美元指数走强", 0.45), ("美元指数站上", 0.35),
    ("美联储加息", 0.45), ("加息", 0.20), ("加息预期", 0.30),
    ("加征关税", 0.45), ("关税上调", 0.45), ("贸易摩擦", 0.25),
    ("避险情绪", 0.25), ("外资流出", 0.30), ("购汇需求", 0.20),
    ("中间价下调", 0.30), ("破7", 0.30),
]

POLICY_WORDS = ["央行", "人民银行", "外汇局", "中间价", "准备金率", "LPR", "MLF",
                "逆回购", "货币政策", "汇率政策", "逆周期", "货币政策委员会"]
DATA_WORDS = ["CPI", "PPI", "PMI", "非农", "GDP", "贸易顺差", "外汇储备",
              "进出口", "社融", "M2", "工业增加值", "零售销售"]
MARKET_WORDS = ["美元指数", "美元兑", "USD/CNY", "USDCNY", "CNH", "离岸", "在岸",
                "技术分析", "机构", "策略", "盘整", "震荡", "支撑", "阻力"]
RISK_WORDS = ["关税", "制裁", "冲突", "地缘", "大选", "贸易战"]

# 相关性词表：强相关直接指向人民币汇率；弱相关是汇率驱动（美联储/关税等）
STRONG_WORDS = ["人民币", "汇率", "外汇", "中间价", "结汇", "购汇", "离岸", "在岸",
                "CNY", "CNH", "美元指数", "美元兑", "贬值", "升值", "汇价", "牌价"]
WEAK_WORDS = ["美元", "央行", "美联储", "人民银行", "外汇局", "加息", "降息", "利率",
              "准备金率", "非农", "CPI", "PMI", "关税", "贸易", "储备", "逆周期", "点阵图"]
# 金额用法会误命中"美元"（如「299美元」「500亿美元」），从相关性里扣除
_AMOUNT_USD = re.compile(r"\d+(?:\.\d+)?\s*亿美元?")

# 工具/导航类页面（非新闻），直接排除
NOISE_TITLE = ["汇率查询", "汇率换算", "实时汇率", "汇率走势图", "外汇牌价", "汇率网",
               "外汇计算器", "汇率计算器", "人民币汇率中间价查询"]

# 政策工具 → 影响期限（越直接的干预工具，传导越快）
HORIZON_POLICY = "1–4周"
HORIZON_DATA = "4–13周"
HORIZON_STRUCT = "13–26周"

_URL_DATE = re.compile(r"/(\d{4}-\d{2}-\d{2})/")
_TIME_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")


def is_noise(title: str) -> bool:
    t = title or ""
    return any(w in t for w in NOISE_TITLE)


def _hits(text: str, table) -> list[tuple[str, float]]:
    return [(kw, w) for kw, w in table if kw in text]


def _score_text(text: str) -> float:
    """存在性计分（每个词最多计一次），避免长摘要靠词频刷高相关性。"""
    s = 0.0
    for w in STRONG_WORDS:
        if w in text:
            s += 2.0
    for w in WEAK_WORDS:
        if w in text:
            s += 1.0
    s -= 1.5 * len(_AMOUNT_USD.findall(text))   # 扣除金额用法
    return max(s, 0.0)


def relevance(title: str, summary: str = "") -> float:
    """汇率相关性 0-1：标题为主（权重 2），摘要为辅（权重 0.6）。

    标题一个相关词都没命中时直接判 0 —— 摘要常含通用模板词，不能单独作为依据。
    """
    t = _score_text(title or "")
    if t <= 0:
        return 0.0
    b = _score_text(summary or "")
    total = t * 2.0 + b * 0.6
    return round(min(total / 8.0, 1.0), 2)


def category(title: str, summary: str = "") -> str:
    text = f"{title} {summary}"
    if any(w in text for w in POLICY_WORDS):
        return "政策"
    if any(w in text for w in DATA_WORDS):
        return "数据"
    if any(w in text for w in RISK_WORDS):
        return "地缘/关税"
    if any(w in text for w in MARKET_WORDS):
        return "市场"
    return "其他"


def horizon(title: str, summary: str = "") -> str:
    text = f"{title} {summary}"
    if any(w in text for w in POLICY_WORDS):
        return HORIZON_POLICY
    if any(w in text for w in DATA_WORDS):
        return HORIZON_DATA
    if any(w in text for w in RISK_WORDS):
        return HORIZON_STRUCT
    return HORIZON_DATA


def extract(title: str, summary: str = "") -> dict:
    """对单条新闻抽取信号。返回 sentiment(-1..1) / impact(0..1) / reason(list) 等。"""
    title = (title or "").strip()
    summary = (summary or "").strip()
    text_title, text_body = title, summary

    score = 0.0
    reasons: list[str] = []
    # 标题权重 1.5，摘要权重 1.0
    for kw, w in _hits(text_title, BULLISH_CNY):
        score += w * 1.5
        reasons.append(f"+{kw}")
    for kw, w in _hits(text_body, BULLISH_CNY):
        score += w * 1.0
        reasons.append(f"+{kw}")
    for kw, w in _hits(text_title, BEARISH_CNY):
        score -= w * 1.5
        reasons.append(f"-{kw}")
    for kw, w in _hits(text_body, BEARISH_CNY):
        score -= w * 1.0
        reasons.append(f"-{kw}")

    # 收敛到 -1..1（3.0 视为满强度）
    sentiment = round(max(-1.0, min(1.0, score / 3.0)), 3)

    # 影响强度：命中数 + 政策主体 + 分类，归一到 0..1
    cat = category(title, summary)
    base = min(len(reasons) / 6.0, 0.6)
    if cat == "政策":
        base += 0.25
    elif cat == "地缘/关税":
        base += 0.20
    elif cat == "数据":
        base += 0.10
    if any(w in f"{title} {summary}" for w in ["央行", "人民银行", "外汇局"]):
        base += 0.10
    impact = round(max(0.0, min(1.0, base)), 2)

    return {
        "sentiment": sentiment,
        "impact": impact,
        "category": cat,
        "horizon": horizon(title, summary),
        "relevance": relevance(title, summary),
        "reasons": reasons[:8],
    }


def parse_published(url: str | None, time_text: str | None, ts: int | None = None) -> str:
    """尽力还原发布时间：
    1) 有 unix 时间戳（滚动 API ctime）直接用；
    2) 否则从 URL 取日期 + 页面上的 HH:MM；
    3) 都没有则用当前时间。
    """
    if ts:
        try:
            return dt.datetime.fromtimestamp(int(ts)).isoformat(timespec="minutes")
        except Exception:
            pass
    date_str = None
    if url:
        m = _URL_DATE.search(url)
        if m:
            date_str = m.group(1)
    hhmm = None
    if time_text:
        m = _TIME_HHMM.match(time_text.strip())
        if m:
            hhmm = f"{int(m.group(1)):02d}:{m.group(2)}"
    if date_str:
        try:
            p = dt.datetime.fromisoformat(f"{date_str}T{hhmm or '00:00'}:00")
            now = dt.datetime.now()
            # 页面时间偶有错位（如跨日/时钟偏差），未来时间一律回退到当前
            if p > now + dt.timedelta(hours=6):
                return now.isoformat(timespec="minutes")
            return p.isoformat(timespec="minutes")
        except Exception:
            pass
    return dt.datetime.now().isoformat(timespec="minutes")


def is_valid(published_at: str, max_age_days: int = 30) -> bool:
    """时间校验：过滤未来时间与过旧新闻，避免异常数据污染聚合。"""
    try:
        p = dt.datetime.fromisoformat(published_at)
    except Exception:
        return False
    now = dt.datetime.now()
    if p > now + dt.timedelta(hours=6):   # 容忍时区/时钟误差
        return False
    if p < now - dt.timedelta(days=max_age_days):
        return False
    return True
