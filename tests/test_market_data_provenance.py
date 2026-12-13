import pandas as pd

from app import config, database, services
from app.data import fetcher


def test_cnh_and_dxy_histories_are_independent_of_onshore_and_spot(monkeypatch):
    history = pd.Series(range(30), index=pd.bdate_range("2025-01-01", periods=30))
    monkeypatch.setattr(fetcher, "fetch_frankfurter_years", lambda _: None)
    monkeypatch.setattr(fetcher, "fetch_cnh_history", lambda: history.copy())
    monkeypatch.setattr(fetcher, "fetch_yahoo", lambda market: None if market == "CNY" else history.copy())
    monkeypatch.setattr(fetcher, "fetch_sina_spot", lambda _: (7.9, "2025-03-01"))

    result = fetcher.fetch_all()

    assert result["CNY"] is None
    for market in ("CNH", "DXY"):
        pd.testing.assert_series_equal(result[market], history)
        assert result[market].attrs["source"] == config.MARKETS[market]["history_source"]


def test_legacy_rows_and_live_spot_cannot_enter_model_history(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "rates.db"))
    database.init_db()
    database.upsert_rates([
        ("2025-01-01", "CNH", 7.10, "cny-derived"),
        ("2025-01-02", "CNH", 7.20, "db-cache"),
        ("2025-01-03", "CNH", 7.30, "demo-seed"),
        ("2025-01-01", "DXY", 102, "fred-sina"),
        ("2025-01-02", "DXY", 103, "db-cache"),
    ])
    for attr, value in (("_series", {}), ("_last_sources", {}), ("_cnh_spot", None),
                        ("_refresh_status", {}), ("_backtest_cache", {})):
        monkeypatch.setattr(services, attr, value)
    monkeypatch.setattr(fetcher, "fetch_all", lambda: dict.fromkeys(config.MARKETS))
    monkeypatch.setattr(fetcher, "fetch_boc_spot", lambda: None)
    monkeypatch.setattr(fetcher, "fetch_sina_spot", lambda _: (7.4, "2025-01-04"))
    monkeypatch.setattr(services, "ensure_ready", lambda: None)
    monkeypatch.setattr(services, "_is_stale", lambda: False)

    services._refresh_data_inner()

    assert services.get_series("CNH") is None
    assert services.get_series("DXY") is None
    assert services.get_latest_rates()["CNH"] == 7.4
    assert services.get_backtest("CNH") == {"error": "真实离岸历史数据不足，无法回测"}

    database.upsert_rates([("2025-01-02", "CNH", 7.25, "sina-daily")])
    services._refresh_data_inner()

    assert services.get_series("CNH").tolist() == [7.25]
    assert services.get_sources()["CNH"] == "db-cache"
    assert database.query_rates("CNH")[0]["source"] == "cny-derived"


def test_sina_day_bars_use_closing_price_and_skip_open_day(monkeypatch):
    from types import SimpleNamespace

    today = pd.Timestamp.now(tz="Asia/Shanghai").normalize().tz_localize(None)
    yesterday = today - pd.Timedelta(days=1)
    payload = (
        f"{yesterday:%Y-%m-%d},7.1,7.0,7.3,7.2,|"
        f"{today:%Y-%m-%d},7.2,7.1,7.5,7.4"
    )

    def get(url, **kwargs):
        assert kwargs["params"]["symbol"] == "fx_susdcnh"
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)

    monkeypatch.setattr(fetcher.requests, "get", get)

    series = fetcher.fetch_cnh_history()
    assert list(series.index) == [yesterday]
    assert series.tolist() == [7.2]
