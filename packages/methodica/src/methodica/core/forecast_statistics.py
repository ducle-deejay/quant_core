from __future__ import annotations

import math

import pandas as pd


def forecast_statistics(
    forecast: pd.Series,
    close: pd.Series,
    bars_per_day: int,
    multiplier: float,
    commission_per_contract: float | pd.Series,
    horizon_bars: int = 1,
    *,
    trading_days_per_year: int,
) -> dict[str, float]:
    forward_change = close.shift(-horizon_bars) - close
    ic = forecast.corr(forward_change / close)
    pnl = forecast * forward_change * multiplier
    cost = forecast.diff().abs().rolling(horizon_bars).sum() * commission_per_contract
    bets_per_year = trading_days_per_year * bars_per_day / horizon_bars
    return {
        f"Sharpe Ratio (IC-based, {trading_days_per_year} days)": (
            (ic - cost.mean() / pnl.std()) * math.sqrt(bets_per_year)
        ),
        f"IC (Pearson, {horizon_bars} bar)": ic,
    }
