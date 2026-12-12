from __future__ import annotations

import math

import pandas as pd

from methodica.instruments.vn30f1m import VN30F1M_MARKET


def forecast_statistics(
    forecast: pd.Series,
    close: pd.Series,
    bars_per_day: int,
    multiplier: float,
    commission_per_contract: float | pd.Series,
    horizon_bars: int = 1,  # Bars a position is held before the next forecast can change it
    trading_days_per_year: int = VN30F1M_MARKET.trading_days_per_year,
) -> dict[str, float]:
    forward_change = close.shift(-horizon_bars) - close
    ic = forecast.corr(forward_change / close)
    pnl = forecast * forward_change * multiplier
    cost = forecast.diff(horizon_bars).abs() * commission_per_contract
    bets_per_year = trading_days_per_year * bars_per_day / horizon_bars
    return {
        f"Sharpe Ratio (IC-based, {trading_days_per_year} days)": (
            (ic - cost.mean() / pnl.std()) * math.sqrt(bets_per_year)
        ),
        f"IC (Pearson, {horizon_bars} bar)": ic,
    }
