import pandas as pd
import pytest

from app import config, services


def test_each_market_calibrates_from_its_own_backtest(monkeypatch):
    markets = ("CNY", "CNH")
    series = {
        market: pd.Series([7.0] * config.MIN_BACKTEST_POINTS, name=market)
        for market in markets
    }
    stats = {
        "CNY": {"direction_hit_rate": 51, "naive_hit_rate": 50, "coverage_pct": 88},
        "CNH": {"direction_hit_rate": 58, "naive_hit_rate": 54, "coverage_pct": 70},
    }
    calls = []

    def backtest(history):
        calls.append(history.name)
        return {"stats": {"4W": stats[history.name]}}

    monkeypatch.setattr(services, "_series", series)
    monkeypatch.setattr(services, "_backtest_cache", {})
    monkeypatch.setattr(services, "_data_version", 1)
    monkeypatch.setattr(services, "_forecasts", {})
    monkeypatch.setattr(services, "_forecast_day", "")
    monkeypatch.setattr(services, "_forecast_version", -1)
    monkeypatch.setattr(services, "_forecast_ready_version", -1)
    monkeypatch.setattr(services, "_is_stale", lambda: False)
    monkeypatch.setattr(services, "run_backtest", backtest)
    monkeypatch.setattr(services, "_coverage_scale_factor", lambda pct: pct / 100)
    monkeypatch.setattr(services, "forecast_market", lambda history, **calibration: calibration)
    monkeypatch.setattr(services.db, "save_predictions", lambda *args, **kwargs: None)

    services.recompute_forecasts()

    assert services.get_forecasts("CNY") == {
        "calib": {"4W": pytest.approx(0.51)}, "coverage_scale": {"4W": 0.88}, "degrade": {"4W"},
    }
    assert services.get_forecasts("CNH") == {
        "calib": {"4W": pytest.approx(0.54)}, "coverage_scale": {"4W": 0.70}, "degrade": set(),
    }
    for market in (*markets, *markets):
        assert services.get_backtest(market)["stats"]["4W"] == stats[market]
    assert calls == list(markets)

    monkeypatch.setattr(services, "_data_version", 2)
    services.get_backtest("CNH")
    assert calls == ["CNY", "CNH", "CNH"]


def test_coverage_scale_keeps_intervals_already_at_target():
    assert services._coverage_scale_factor(80) == pytest.approx(1)
    assert services._coverage_scale_factor(70) > 1
    assert services._coverage_scale_factor(90) < 1
