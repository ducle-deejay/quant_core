import pandas as pd

from methodica.backtest.analyzer import closed_position_pnls
from methodica.backtest.runner import pnl_frame


def test_a_flip_closes_the_position_and_opens_a_new_one():
    index = pd.date_range("2024-01-02 02:00", periods=7, freq="min", tz="UTC")
    contracts = pd.Series([0, 2, 3, -1, -1, 0, 0], index=index, dtype=float)
    close = pd.Series([100, 101, 103, 102, 100, 99, 99], index=index, dtype=float)

    realized_pnls = closed_position_pnls(contracts, close, multiplier=1.0, cost_per_contract=0.5)

    assert realized_pnls == [-2.0, 2.0]
    assert sum(realized_pnls) == pnl_frame(contracts, close, 1.0, 0.5).net_pnl.sum()
