import numpy as np
import pandas as pd

from methodica.backtest.analyzer import performance_statistics
from methodica.backtest.forecast import combination_weights
from methodica.backtest.forecast import refine_forecast
from methodica.backtest.sizing import optimal_position
from methodica.backtest.sizing import target_contracts
from methodica.common.dataset import load_bars
from methodica.common.dataset import load_instrument
from methodica.common.resampling import session_bars
from methodica.common.sample_split import sample_window
from methodica.common.signals import aligned_signals
from methodica.core.costs import cost_per_contract
from methodica.core.costs import money_amount
from methodica.core.labeler import fit_mask
from methodica.core.labeler import forward_return
from methodica.core.signal_processor import standardize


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
    multiplier = instrument["multiplier"]
    margin_init = instrument["margin_init"] if margin_init is None else margin_init
    book_size = money_amount(book_size)
    cost = cost_per_contract(commission, slippage, multiplier)

    src = load_bars(instrument_id)
    bars = session_bars(src, timeframe)

    start, end = sample_window(sample)
    signals = aligned_signals(alphas, src, bars.index)
    fwd_ret = forward_return(bars.close, horizon)
    train = fit_mask(bars.index, horizon)
    standardized_signals = standardize(signals, train)
    weights = combination_weights(standardized_signals, fwd_ret, train)

    vol = volatility_model(bars, timeframe, horizon)
    in_window = bars.index < end
    bars, signals, vol = bars[in_window], signals[in_window], vol[in_window]
    standardized_signals = standardized_signals[in_window]
    test = bars.index >= start

    refined_forecast = refine_forecast(standardized_signals, weights, vol)
    position = optimal_position(refined_forecast, vol, risk_aversion)
    contracts = target_contracts(position, bars.close, book_size, multiplier, margin_init)
    contracts = trade_only_in_window(contracts, test)
    pnl = pnl_frame(contracts, bars.close, multiplier, cost)
    results = (
        bars.join(signals)
        .assign(vol=vol, refined_forecast=refined_forecast, position=position)
        .join(pnl)[test]
    )
    performance = performance_statistics(
        results, "refined_forecast", book_size, timeframe, horizon, multiplier, cost
    )

    return results, performance
