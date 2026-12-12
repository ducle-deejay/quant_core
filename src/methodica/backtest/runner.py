import numpy as np
import pandas as pd

from methodica.backtest.analyzer import performance_statistics
from methodica.backtest.sizing import optimal_position
from methodica.backtest.sizing import target_contracts
from methodica.common.dataset import load_bars
from methodica.common.dataset import load_instrument
from methodica.common.dataset import load_market
from methodica.common.sample_split import sample_window
from methodica.core.costs import cost_per_contract
from methodica.core.costs import money_amount
from methodica.core.forecast import forecast_bars


def pnl_frame(contracts, close, multiplier, cost_per_contract):
    traded_contracts = contracts.diff().fillna(contracts)
    pnl = contracts.shift(1) * close.diff() * multiplier + 0.0
    cost = traded_contracts.abs() * cost_per_contract
    return pd.DataFrame(
        {
            "contracts": contracts,
            "traded_contracts": traded_contracts,
            "pnl": pnl,
            "cost": cost,
            "net_pnl": pnl - cost,
        }
    )


def trade_only_in_window(contracts, test):
    contracts = contracts.where(test, 0.0)
    contracts.iloc[np.flatnonzero(test)[-1]] = 0.0
    return contracts


def run_backtest(
    *,
    instrument_id,
    timeframe,
    alphas,
    sample="IS",
    horizon=10,
    book_size,
    commission,
    slippage=0.0,
    margin_init=None,
    volatility_model,
    risk_aversion,
):
    if sample not in ("IS", "OS"):
        raise ValueError(f"sample must be 'IS' or 'OS', got {sample!r}")

    instrument = load_instrument(instrument_id)
    market = load_market(instrument_id)
    multiplier = instrument["multiplier"]
    margin_init = instrument["margin_init"] if margin_init is None else margin_init
    book_size = money_amount(book_size)

    start, end = sample_window(sample)
    bars = forecast_bars(
        load_bars(instrument_id), alphas, market, timeframe, horizon, volatility_model
    )
    bars = bars[bars.index < end]
    test = bars.index >= start

    position = optimal_position(bars.refined_forecast, bars.vol, risk_aversion)
    contracts = target_contracts(
        position, bars.close, book_size, multiplier, margin_init, instrument["size_increment"]
    )
    contracts = trade_only_in_window(contracts, test)
    cost = cost_per_contract(commission, slippage, multiplier, market, bars.close)
    pnl = pnl_frame(contracts, bars.close, multiplier, cost)
    results = bars.assign(position=position).join(pnl)[test]
    test_cost = cost[test] if isinstance(cost, pd.Series) else cost
    performance = performance_statistics(
        results, "refined_forecast", book_size, timeframe, horizon, multiplier, test_cost, market
    )

    return results, performance
