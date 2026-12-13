"""宏观指标自动更新：FRED（圣路易斯联储）无 Key CSV 接口
自动更新项：
- FEDFUNDS          联邦基金有效利率 -> fed_rate_upper
- CPIAUCSL          美国CPI（计算同比） -> us_cpi_yoy
- CHNCPIALLMINMEI   中国CPI指数（OECD，计算同比） -> china_cpi_yoy
其余指标（PMI/LPR/顺差/外储/关税）保留手工维护 data/macro.json
"""
import io
import json
import datetime as dt
import requests
import pandas as pd
from .. import config

FRED_SERIES = {
    "fed_rate_upper": {
        "id": "FEDFUNDS", "source": "美联储 FRED（有效联邦基金利率）",
        "extract": "level",  # 取最新两期
    },
    "us_cpi_yoy": {
        "id": "CPIAUCSL", "source": "美国劳工统计局 BLS（经 FRED）",
        "extract": "yoy",
    },
    "china_cpi_yoy": {
        "id": "CHNCPIALLMINMEI", "source": "OECD 中国CPI指数（经 FRED）",
        "extract": "yoy",
    },
}


def _fetch_series(series_id: str) -> pd.Series | None:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        if r.text.lstrip().startswith("<"):  # HTML 错误页
            return None
        df = pd.read_csv(io.StringIO(r.text))
        df.columns = ["date", "value"]
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        df = df.dropna()
        if df.empty:
            return None
        s = pd.Series(df["value"].values, index=pd.to_datetime(df["date"]))
        return s.sort_index()
    except Exception:
        return None


def update_macro() -> dict:
    """拉取 FRED 并合并进 data/macro.json，返回更新报告"""
    try:
        with open(config.MACRO_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}

    report = {}
    for key, spec in FRED_SERIES.items():
        s = _fetch_series(spec["id"])
        if s is None or len(s) < 13:
            report[key] = "skip（数据源不可达）"
            continue
        if spec["extract"] == "level":
            value = round(float(s.iloc[-1]), 2)
            prev = round(float(s.iloc[-2]), 2)
            as_of = s.index[-1].strftime("%Y-%m-%d")
        else:  # 同比
            if len(s) < 13:
                report[key] = "skip（序列过短）"
                continue
            yoy = s.pct_change(12).dropna() * 100
            if yoy.empty:
                report[key] = "skip（同比不可算）"
                continue
            value = round(float(yoy.iloc[-1]), 1)
            prev = round(float(yoy.iloc[-2]), 1)
            as_of = s.index[-1].strftime("%Y-%m-%d")

        old = data.get(key, {})
        data[key] = {
            "value": value,
            "prev": prev,
            "as_of": as_of,
            "source": spec["source"],
        }
        report[key] = {
            "value": value, "prev": prev, "as_of": as_of,
            "changed": old.get("value") != value,
        }

    data["_comment"] = "宏观经济指标快照。fed_rate_upper/us_cpi_yoy/china_cpi_yoy 每日自动从 FRED 更新；其余项请手工维护。"
    data["_updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    try:
        with open(config.MACRO_CONFIG, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        report["error"] = str(e)
    return report
