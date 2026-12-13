from app.analysis.simulator import simulate


def forecast(end=7.2, p10=7.0, p90=7.4):
    return {
        "end": end,
        "p10_end": p10,
        "p90_end": p90,
        "direction": "美元走强 / 人民币贬值",
    }


def test_settle_probability_is_high_when_future_rate_is_above_current():
    result = simulate(100_000, "settle", "4W", 7.0, forecast())

    assert result["prob_better_than_now"] > 50


def test_buy_probability_is_low_when_future_rate_is_above_current():
    result = simulate(100_000, "buy", "4W", 7.0, forecast())

    assert result["prob_better_than_now"] < 50


def test_probability_is_neutral_when_forecast_equals_current():
    result = simulate(100_000, "settle", "4W", 7.0, forecast(end=7.0))

    assert result["prob_better_than_now"] == 50.0
