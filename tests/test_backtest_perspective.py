import pandas as pd

from app import config
from app.forecast import backtest


def test_waiting_benefit_depends_on_exchange_direction(monkeypatch):
    monkeypatch.setattr(config, "MIN_BACKTEST_POINTS", 1)
    monkeypatch.setattr(backtest, "_fit_arima", lambda *args: None)
    monkeypatch.setattr(backtest, "_fit_holt", lambda *args: None)
    history = pd.Series(
        [7.0] * 5 + [7.1] * 5 + [7.0] * 10,
        index=pd.bdate_range("2026-01-05", periods=20),
    )

    result = backtest.run_backtest(history, horizons=["1W"])

    stats = result["stats"]["1W"]
    assert stats["n"] == 3
    assert stats["settle_better_pct"] == 33.3
    assert stats["buy_better_pct"] == 33.3
    assert [row["rate_change"] for row in result["detail"]["1W"]] == [0.1, -0.1, 0.0]
