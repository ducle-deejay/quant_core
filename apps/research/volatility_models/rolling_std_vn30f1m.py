from __future__ import annotations

import pandas as pd

from methodica.common.resampling import bars_per_day
from methodica.instruments.vn30f1m import VN30F1M_SESSIONS


WINDOW_DAYS = 20
TIMEFRAME = "30-MINUTE"


def volatility(bars: pd.DataFrame, horizon: int) -> pd.Series:
    return (
        bars.close.pct_change(horizon)
        .rolling(WINDOW_DAYS * bars_per_day(TIMEFRAME, VN30F1M_SESSIONS))
        .std()
    )
