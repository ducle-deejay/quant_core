import numpy as np
import pandas as pd
import pytest

from methodica.backtest.analyzer import closed_position_pnls
from methodica.backtest.runner import pnl_frame


def test_a_flip_closes_the_position_and_opens_a_new_one():
    index = pd.date_range("2024-01-02 02:00", periods=7, freq="min", tz="UTC")
    contracts = pd.Series([0, 2, 3, -1, -1, 0, 0], index=index, dtype=float)
    close = pd.Series([100, 101, 103, 102, 100, 99, 99], index=index, dtype=float)

    realized_pnls = closed_position_pnls(contracts, close, multiplier=1.0, cost_per_contract=0.5)

    assert realized_pnls == [-2.0, 2.0]
    assert sum(realized_pnls) == pnl_frame(contracts, close, 1.0, 0.5).net_pnl.sum()


def test_return_statistics_match_nautilus():
    from nautilus_trader.analysis import MaxDrawdown
    from nautilus_trader.analysis import ReturnsAverage
    from nautilus_trader.analysis import ReturnsVolatility
    from nautilus_trader.analysis import SharpeRatio
    from nautilus_trader.analysis import WinRate

    from methodica.backtest.analyzer import max_drawdown
    from methodica.backtest.analyzer import returns_volatility
    from methodica.backtest.analyzer import sharpe_ratio
    from methodica.backtest.analyzer import win_rate

    rng = np.random.default_rng(1)
    values = rng.normal(0.001, 0.05, 500)
    values[::7] = 0.0
    values[100] = -1.5
    returns = pd.Series(values, index=pd.date_range("2024-01-01", periods=500, freq="D", tz="UTC"))
    nautilus_returns = {int(ts.value): value for ts, value in returns.items()}
    pnls = [*rng.normal(0, 1, 50), 0.0, 0.0]

    for days in (252, 365):
        assert sharpe_ratio(returns, days) == pytest.approx(
            SharpeRatio(days).calculate_from_returns(nautilus_returns)
        )
        assert returns_volatility(returns, days) == pytest.approx(
            ReturnsVolatility(days).calculate_from_returns(nautilus_returns)
        )
    assert returns.mean() == pytest.approx(
        ReturnsAverage().calculate_from_returns(nautilus_returns)
    )
    assert max_drawdown(returns) == pytest.approx(
        MaxDrawdown().calculate_from_returns(nautilus_returns)
    )
    assert win_rate(pnls) == pytest.approx(WinRate().calculate_from_realized_pnls(pnls))
