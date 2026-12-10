from __future__ import annotations

import pandas as pd

def alpha(bars: pd.DataFrame) -> pd.Series:
    close = bars["close"]
    fast = close.ewm(span=10, adjust=False, min_periods=10).mean()
    slow = close.ewm(span=20, adjust=False, min_periods=20).mean()
    price_std = close.diff().rolling(20).std()
    return (fast - slow) / price_std
