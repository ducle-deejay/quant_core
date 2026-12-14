from __future__ import annotations

from bisect import bisect_right
from decimal import Decimal

import numpy as np
import pandas as pd


PriceIncrements = tuple[tuple[int, Decimal], ...]


def price_increments_from(*changes: tuple[str, str]) -> PriceIncrements:
    return tuple(
        (pd.Timestamp(start, tz="UTC").value, Decimal(increment)) for start, increment in changes
    )


def price_increment_at(price_increments: PriceIncrements, ts: int) -> Decimal:
    index = bisect_right(price_increments, ts, key=lambda entry: entry[0]) - 1
    if index < 0:
        first_start = price_increments[0][0]
        raise ValueError(f"No price increment in effect at {ts}, first starts at {first_start}")
    return price_increments[index][1]


def finest_price_increment(price_increments: PriceIncrements) -> Decimal:
    return min(increment for _, increment in price_increments)


def price_increment_series(price_increments: PriceIncrements, index: pd.DatetimeIndex) -> pd.Series:
    starts = np.array([start for start, _ in price_increments])
    increments = np.array([float(increment) for _, increment in price_increments])
    position = np.searchsorted(starts, index.as_unit("ns").asi8, side="right") - 1
    if (position < 0).any():
        raise ValueError(f"No price increment in effect at {index[position < 0][0]}")
    return pd.Series(increments[position], index=index)
