"""多源汇率数据采集（中国大陆环境优化版）
数据源优先级（免翻墙、免 Key 优先）：
- 在岸 CNY：Frankfurter（欧央行官方价，主）→ Yahoo（备）→ 演示数据
- 离岸 CNH：新浪 USD/CNH 独立日线与最新报价
- 美元指数 DXY：Yahoo Finance DX-Y.NYB 历史
- 中国银行现汇买入价：中行官网（借鉴 Daily-USD-CNY-Dashboard）
- 在岸 CNY 无历史缓存时回退演示数据并明确标注
每类数据源调用均记录健康度（成功/失败/耗时/可用率），供监控与自动降级。
"""
import re
import time
import datetime as dt
import numpy as np
import pandas as pd
import requests
from .. import config

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
SINA_HEADERS = {**UA, "Referer": "https://finance.sina.com.cn"}


# ================ 数据源健康度 ================
_health: dict[str, dict] = {}


def _track(source: str, ok: bool, ms: float):
    h = _health.setdefault(source, {"success": 0, "fail": 0, "total_ms": 0.0, "calls": 0,
                                    "last": None, "last_status": None})
    h["calls"] += 1
    h["success" if ok else "fail"] += 1
    h["total_ms"] += ms
    h["last"] = dt.datetime.now().isoformat(timespec="seconds")
    h["last_status"] = "ok" if ok else "fail"


def health_report() -> dict:
    out = {}
    for k, v in _health.items():
        out[k] = {
            "success": v["success"], "fail": v["fail"], "calls": v["calls"],
            "avg_ms": round(v["total_ms"] / v["calls"], 1) if v["calls"] else 0,
            "last_status": v["last_status"], "last": v["last"],
            "avail": round(100 * v["success"] / v["calls"], 1) if v["calls"] else None,
        }
    return out


def _get(url: str, headers: dict | None = None, timeout: int = 15) -> requests.Response | None:
    t0 = time.time()
    source = "http"
    try:
        r = requests.get(url, headers=headers or UA, timeout=timeout)
        r.raise_for_status()
        return r
    except Exception:
        return None
    finally:
        # source 由调用方在成功/失败后补充，这里不覆盖
        pass


# ================ 各数据源 ================
def fetch_frankfurter_years(market: str) -> pd.Series | None:
    """Frankfurter: USD->CNY 官方参考价日频"""
    symbol = config.MARKETS[market].get("frankfurter")
    if not symbol:
        return None
    start = (dt.date.today() - dt.timedelta(days=365 * config.HISTORY_YEARS)).isoformat()
    url = f"https://api.frankfurter.dev/v1/{start}..?base=USD&symbols={symbol}"
    t0 = time.time()
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        rates = r.json().get("rates", {})
        ok = bool(rates)
        if not rates:
            return None
        data = {d: v[symbol] for d, v in rates.items() if symbol in v}
        s = pd.Series(data, dtype=float)
        s.index = pd.to_datetime(s.index)
        _track("frankfurter", True, (time.time() - t0) * 1000)
        return s.sort_index()
    except Exception:
        _track("frankfurter", False, (time.time() - t0) * 1000)
        return None


def fetch_yahoo(market: str) -> pd.Series | None:
    """Yahoo Finance 日线（备源），query1/query2 双主机"""
    ticker = config.MARKETS[market].get("yahoo")
    if not ticker:
        return None
    rng = f"?range={min(config.HISTORY_YEARS, 10)}y&interval=1d"
    for host in ("query1", "query2"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{ticker}{rng}"
        t0 = time.time()
        try:
            r = requests.get(url, headers=UA, timeout=15)
            r.raise_for_status()
            result = r.json()["chart"]["result"][0]
            if result.get("meta", {}).get("symbol") != ticker:
                raise ValueError("Yahoo 返回的行情代码与请求不符")
            ts = result["timestamp"]
            closes = result["indicators"]["quote"][0]["close"]
            s = pd.Series(closes, index=pd.to_datetime(ts, unit="s").normalize(), dtype=float)
            s = s.dropna().sort_index()
            ok = len(s) >= config.MIN_FORECAST_POINTS
            _track("yahoo", ok, (time.time() - t0) * 1000)
            if ok:
                return s
        except Exception:
            _track("yahoo", False, (time.time() - t0) * 1000)
            continue
    return None


def fetch_cnh_history() -> pd.Series | None:
    """读取新浪独立 USD/CNH 日线，取日线收盘价。"""
    url = "https://vip.stock.finance.sina.com.cn/forex/api/json.php/NewForexService.getDayKLine"
    t0 = time.time()
    try:
        response = requests.get(url, params={"symbol": SINA_SPOT_SYMBOL["CNH"]},
                                headers=SINA_HEADERS, timeout=15)
        response.raise_for_status()
        today = pd.Timestamp.now(tz="Asia/Shanghai").normalize().tz_localize(None)
        start = today - pd.DateOffset(years=config.HISTORY_YEARS)
        data = {}
        for bar in response.json().split("|"):
            if not bar:
                continue
            date, _, _, _, close = bar.split(",")[:5]
            stamp, rate = pd.Timestamp(date), float(close)
            if start <= stamp < today and np.isfinite(rate) and rate > 0:
                data[stamp] = rate
        history = pd.Series(data, dtype=float).sort_index()
        ok = len(history) >= config.MIN_FORECAST_POINTS
        _track("sina-daily", ok, (time.time() - t0) * 1000)
        return history if not history.empty else None
    except (requests.RequestException, AttributeError, TypeError, ValueError):
        _track("sina-daily", False, (time.time() - t0) * 1000)
        return None


def fetch_sina_spot(symbol: str) -> tuple[float, str] | None:
    """新浪财经实时报价（免 Key、国内可达）。返回 (最新价, 日期)。
    symbol 示例：DINIW(美元指数)、fx_susdcny(在岸)、fx_susdcnh(离岸)"""
    url = f"https://hq.sinajs.cn/list={symbol}"
    t0 = time.time()
    try:
        r = requests.get(url, headers=SINA_HEADERS, timeout=8)
        r.raise_for_status()
        r.encoding = "gbk"
        m = re.search(r'"([^"]*)"', r.text)
        if not m:
            _track("sina", False, (time.time() - t0) * 1000)
            return None
        fields = m.group(1).split(",")
        if len(fields) < 3 or not fields[1]:
            _track("sina", False, (time.time() - t0) * 1000)
            return None
        val = float(fields[1])
        date = fields[-1] if re.match(r"\d{4}-\d{2}-\d{2}", fields[-1]) else str(dt.date.today())
        _track("sina", True, (time.time() - t0) * 1000)
        return val, date
    except Exception:
        _track("sina", False, (time.time() - t0) * 1000)
        return None


def fetch_boc_spot() -> pd.Series | None:
    """中国银行 USD 现汇买入价（借鉴 Daily-USD-CNY-Dashboard）"""
    t0 = time.time()
    try:
        from bs4 import BeautifulSoup
        resp = requests.get("https://www.boc.cn/sourcedb/whpj/", headers=UA, timeout=12)
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")
        for tr in soup.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) < 8 or tds[0].get_text(strip=True) != "美元":
                continue
            rate = float(tds[1].get_text(strip=True)) / 100.0
            raw = f"{tds[6].get_text(strip=True)} {tds[7].get_text(strip=True)}"
            m = re.search(r"(\d{4}[\./-]\d{2}[\./-]\d{2})", raw)
            if not m:
                return None
            date = m.group(1).replace(".", "-").replace("/", "-")
            s = pd.Series([rate], index=pd.to_datetime([date]))
            _track("boc", True, (time.time() - t0) * 1000)
            return s
    except Exception:
        _track("boc", False, (time.time() - t0) * 1000)
        return None
    return None


def demo_seed(market: str) -> pd.Series:
    """确定性演示数据（离线兜底）"""
    rng = np.random.default_rng(42 if market == "CNY" else 7)
    base = {"CNY": 7.12, "CNH": 7.14, "DXY": 103.5}[market]
    n = 365 * config.HISTORY_YEARS
    idx = pd.bdate_range(end=dt.date.today(), periods=n)
    steps = rng.normal(0, 0.0028, n)
    drift = np.sin(np.linspace(0, 8, n)) * 0.0006
    levels = base * np.exp(np.cumsum(steps + drift))
    s = pd.Series(levels, index=idx, dtype=float)
    s.attrs["source"] = "demo-seed"
    return s


def fetch_all(force: bool = False) -> dict[str, pd.Series | None]:
    """抓取全部市场；逐源尝试（失败自动重试 1 次）、国产源优先。
    返回每个市场的历史序列，或在数据源不可用时返回 None。"""
    out = {}

    # CNY 在岸：Frankfurter 主（重试1次）→ Yahoo 备
    cny = None
    for _ in range(2):
        cny = fetch_frankfurter_years("CNY")
        if cny is not None and len(cny) >= 30:
            break
    if cny is None or len(cny) < 30:
        cny = fetch_yahoo("CNY")
    out["CNY"] = cny if (cny is not None and len(cny) >= 30) else None
    if out["CNY"] is not None:
        out["CNY"].attrs.setdefault("source", "live")

    # 分别拉取真实离岸和 ICE 美元指数日线，保留独立数据来源。
    histories = {"CNH": fetch_cnh_history(), "DXY": fetch_yahoo("DXY")}
    for market, history in histories.items():
        if history is not None and len(history) >= config.MIN_FORECAST_POINTS:
            history.attrs["source"] = config.MARKETS[market]["history_source"]
            out[market] = history
        else:
            out[market] = None

    return out


# 新浪实时点代码（供 DB 兜底时补充最新价格）
SINA_SPOT_SYMBOL = {"CNY": "fx_susdcny", "CNH": "fx_susdcnh"}
