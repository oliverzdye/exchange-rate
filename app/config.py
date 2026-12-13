"""全局配置"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "exchange_rate.db"))
MACRO_CONFIG = os.path.join(DATA_DIR, "macro.json")

# 跨域来源（逗号分隔；默认 * 允许所有。生产部署时建议配置为 EdgeOne Pages 前端域名）
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "*")

# 期限 -> 交易日数（以周为单个区间：1周=5 个交易日；4周≈1个月，13周≈3个月，26周≈6个月）
HORIZONS = {"1W": 5, "2W": 10, "4W": 20, "8W": 40, "13W": 65, "26W": 130}

MARKETS = {
    "CNY": {"name": "USD/CNY 在岸人民币", "yahoo": "CNY=X", "frankfurter": "CNY"},
    "CNH": {"name": "USD/CNH 离岸人民币", "history_source": "sina-daily", "frankfurter": None},
    "DXY": {"name": "美元指数", "yahoo": "DX-Y.NYB", "history_source": "yahoo", "frankfurter": None},
}

MIN_FORECAST_POINTS = 30
MIN_BACKTEST_POINTS = 400

# 历史数据回溯年数
HISTORY_YEARS = 5

# ---------- 行情数据每日刷新 ----------
# 后台刷新周期（秒，默认 6h）；连续失败时按 DATA_RETRY_SEC 重试
DATA_REFRESH_INTERVAL_SEC = int(os.environ.get("DATA_REFRESH_INTERVAL_SEC", "21600"))
DATA_RETRY_SEC = int(os.environ.get("DATA_RETRY_SEC", "1800"))
# 超过该时长没有成功刷新即视为陈旧，下一次接口请求会同步补刷
DATA_MAX_AGE_HOURS = float(os.environ.get("DATA_MAX_AGE_HOURS", "26"))

# 因素类别权重（汇总到多空力量条）
CATEGORY_WEIGHTS = {
    "宏观经济": 0.30,
    "货币政策": 0.30,
    "贸易与资本流动": 0.25,
    "市场情绪": 0.15,
}

# 可选 LLM 报告增强（未配置时自动使用模板引擎）
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

# 预警 webhook（可选，触发时 POST JSON）
ALERT_WEBHOOK_URL = os.environ.get("ALERT_WEBHOOK_URL", "")

# ---------- 新闻爬虫（新浪财经） ----------
NEWS_ENABLED = os.environ.get("NEWS_ENABLED", "1") == "1"
NEWS_SOURCE_URL = os.environ.get("NEWS_SOURCE_URL", "https://finance.sina.com.cn/forex/")
# 后台抓取间隔（秒），默认 1 小时；与行情每 6 小时刷新解耦，新闻更新更频繁
NEWS_INTERVAL_SEC = int(os.environ.get("NEWS_INTERVAL_SEC", "3600"))
# 新闻时间窗口（天）：只抓取最近一周内发布的新闻，库内同步按该窗口清理
NEWS_RETENTION_DAYS = int(os.environ.get("NEWS_RETENTION_DAYS", "7"))
# 单次最多入库条数
NEWS_MAX_ITEMS = int(os.environ.get("NEWS_MAX_ITEMS", "60"))
# 情绪聚合时间窗口（小时）
NEWS_WINDOW_HOURS = int(os.environ.get("NEWS_WINDOW_HOURS", "72"))
# 正文来源解析：并发抓取正文页的线程数 / 单页超时（秒）
NEWS_DETAIL_WORKERS = int(os.environ.get("NEWS_DETAIL_WORKERS", "6"))
NEWS_DETAIL_TIMEOUT = float(os.environ.get("NEWS_DETAIL_TIMEOUT", "10"))
