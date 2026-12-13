import importlib

import pandas as pd


def test_forecast_engine_imports_without_statsmodels():
    engine = importlib.import_module("app.forecast.engine")

    assert hasattr(engine, "forecast_market")


def test_fallback_forecast_is_explicitly_degraded(monkeypatch):
    engine = importlib.import_module("app.forecast.engine")
    monkeypatch.setattr(engine, "MODEL_BACKEND", "fallback")
    monkeypatch.setattr(engine, "ARIMA", None)
    monkeypatch.setattr(engine, "ExponentialSmoothing", None)
    series = pd.Series(
        [7.0 + i * 0.001 for i in range(40)],
        index=pd.bdate_range("2026-01-01", periods=40),
    )

    result = engine.forecast_market(series)

    assert result["4W"]["model_backend"] == "fallback"
    assert result["4W"]["degraded"] is True
