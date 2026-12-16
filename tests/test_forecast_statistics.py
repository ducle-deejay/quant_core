from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from methodica.core.forecast_statistics import forecast_statistics


@pytest.mark.parametrize("horizon_bars", [1, 3])
def test_ic_pairs_forecast_with_the_return_after_it(horizon_bars: int) -> None:
    close = pd.Series(1000 + np.random.default_rng(7).normal(size=500).cumsum())
    forward_return = close.shift(-horizon_bars) / close - 1
    backward_return = close / close.shift(horizon_bars) - 1

    ic_name = f"IC (Pearson, {horizon_bars} bar)"
    contract = {
        "bars_per_day": 9,
        "multiplier": 100_000,
        "commission_per_contract": 22_750,
        "trading_days_per_year": 252,
    }
    forward_ic = forecast_statistics(forward_return, close, **contract, horizon_bars=horizon_bars)[
        ic_name
    ]
    backward_ic = forecast_statistics(
        backward_return, close, **contract, horizon_bars=horizon_bars
    )[ic_name]

    assert forward_ic == pytest.approx(1.0)
    assert abs(backward_ic) < 0.5


@pytest.mark.parametrize("horizon_bars", [1, 5, 20])
def test_cost_accrues_on_every_bar_of_the_bet(horizon_bars: int) -> None:
    rng = np.random.default_rng(7)
    close = pd.Series(1000 + rng.normal(size=5000).cumsum())
    forecast = pd.Series(rng.normal(size=5000))
    contract = {"bars_per_day": 9, "multiplier": 1, "trading_days_per_year": 252}
    sharpe_name = "Sharpe Ratio (IC-based, 252 days)"

    gross = forecast_statistics(
        forecast, close, **contract, commission_per_contract=0.0, horizon_bars=horizon_bars
    )[sharpe_name]
    net = forecast_statistics(
        forecast, close, **contract, commission_per_contract=1.0, horizon_bars=horizon_bars
    )[sharpe_name]

    pnl_std = (forecast * (close.shift(-horizon_bars) - close)).std()
    bets_per_year = 252 * 9 / horizon_bars
    expected_drag = horizon_bars * forecast.diff().abs().mean() / pnl_std * np.sqrt(bets_per_year)
    assert gross - net == pytest.approx(expected_drag, rel=0.01)
