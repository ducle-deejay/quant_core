import numpy as np
import pandas as pd

from methodica.common.resampling import session_bars
from methodica.common.signals import aligned_signals
from methodica.core.labeler import fit_mask
from methodica.core.labeler import forward_return
from methodica.core.signal_processor import apply_standardization
from methodica.core.signal_processor import standardization_params


BPS = 10_000


def combination_weights(standardized_signals, fwd_ret, train):
    ic = standardized_signals[train].corrwith(fwd_ret[train])
    rho = standardized_signals[train].corr()
    return pd.Series(np.linalg.solve(rho, ic), index=standardized_signals.columns)


def refine_forecast(signals, weights, predicted_volatility):
    return predicted_volatility * (signals @ weights) * BPS


def standardized_signals(signals, standardization):
    return pd.DataFrame(
        {
            name: apply_standardization(signals[name], params)
            for name, params in standardization.items()
        }
    )


def fit_forecast(signals, fwd_ret, train):
    standardization = {
        name: standardization_params(signals[name], train) for name in signals.columns
    }
    weights = combination_weights(standardized_signals(signals, standardization), fwd_ret, train)
    return standardization, weights


def apply_forecast(signals, standardization, weights, predicted_volatility):
    return refine_forecast(
        standardized_signals(signals, standardization), weights, predicted_volatility
    )


def forecast_bars(src, alphas, market, timeframe, horizon, volatility_model):
    bars = session_bars(src, timeframe, market.sessions)
    signals = aligned_signals(alphas, src, bars.index, market.sessions)
    standardization, weights = fit_forecast(
        signals, forward_return(bars.close, horizon), fit_mask(bars.index, horizon)
    )
    vol = volatility_model(bars, timeframe, horizon)
    refined_forecast = apply_forecast(signals, standardization, weights, vol)
    return bars.join(signals).assign(vol=vol, refined_forecast=refined_forecast)
