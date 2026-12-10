from __future__ import annotations

import pandas as pd

from nautilus_bridge.alphas.session_resampling import bars_per_day
from nautilus_bridge.instruments.derivatives.futures.binance_usdm import BINANCE_USDM_SESSIONS

WINDOW_DAYS = 20


def volatility(bars: pd.DataFrame, horizon: int) -> pd.Series:
    return bars.close.pct_change(horizon).rolling(WINDOW_DAYS * bars_per_day("1-MINUTE", BINANCE_USDM_SESSIONS)).std()
