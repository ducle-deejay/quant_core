from __future__ import annotations

from decimal import Decimal

import numpy as np
import pandas as pd

from market_data.sources.binance.extract import DailyBar


ONE_MINUTE_NS = 60 * 10**9


def drop_repeated_ids(trades: pd.DataFrame, previous_id: int | None) -> tuple[pd.DataFrame, int]:
    ids = trades["id"].to_numpy()
    repeated = ids == np.concatenate([[ids[0] - 1 if previous_id is None else previous_id], ids[:-1]])
    return trades[~repeated], int(repeated.sum())


def validate_trades(
    trades: pd.DataFrame,
    previous_id: int | None,
    previous_ts: int | None,
    start: int,
    end: int,
    price_precision: int,
    size_precision: int,
) -> None:
    ids = trades["id"].to_numpy()
    steps = np.diff(ids, prepend=ids[0] - 1 if previous_id is None else previous_id)
    if (steps < 1).any():
        raise ValueError(f"trade id {ids[int(np.flatnonzero(steps < 1)[0])]} does not increase")
    ts = trades["ts_event"].to_numpy()
    if (np.diff(ts, prepend=ts[0] if previous_ts is None else previous_ts) < 0).any():
        raise ValueError("trade time goes backwards")
    if not (start <= ts[0] and ts[-1] < end):
        raise ValueError("trades outside the file's day")
    price, qty = trades["price"].to_numpy(), trades["qty"].to_numpy()
    if (price <= 0).any() or (qty <= 0).any():
        raise ValueError("non-positive trade price or quantity")
    _check_decimals("trade price", price, price_precision)
    _check_decimals("trade quantity", qty, size_precision)


def validate_bars(bars: pd.DataFrame, start: int, end: int, price_precision: int, size_precision: int) -> None:
    ts = bars["ts_event"].to_numpy()
    if not (start <= ts[0] and ts[-1] < end):
        raise ValueError("bars outside the file's day")
    steps = np.diff(ts)
    if (steps <= 0).any() or (steps % ONE_MINUTE_NS).any():
        raise ValueError("bar open times are not increasing whole minutes")
    open_, high, low, close = (bars[name].to_numpy() for name in ("open", "high", "low", "close"))
    if (high < np.maximum(open_, close)).any() or (low > np.minimum(open_, close)).any() or (low <= 0).any():
        raise ValueError("bar high, low, open and close are inconsistent")
    if (bars["volume"].to_numpy() < 0).any() or (bars["count"].to_numpy() < 0).any():
        raise ValueError("negative bar volume or count")
    _check_decimals("bar price", np.concatenate([open_, high, low, close]), price_precision)
    _check_decimals("bar volume", bars["volume"].to_numpy(), size_precision)


def size_units(quantities: np.ndarray, size_precision: int) -> int:
    return int(np.round(quantities * 10.0**size_precision).astype(np.int64).sum())


def daily_bar_difference(trades: int, units: int, daily_bar: DailyBar | None, size_precision: int) -> str | None:
    if daily_bar is None:
        return "no Binance daily bar"
    bar_units = int(Decimal(daily_bar.volume).scaleb(size_precision))
    if trades == daily_bar.trades and units == bar_units:
        return None
    side = "missing" if trades < daily_bar.trades else "extra" if trades > daily_bar.trades else "volume differs"
    return f"{side}: trades={trades} bar_trades={daily_bar.trades} volume={units / 10**size_precision} bar_volume={daily_bar.volume}"


def _check_decimals(name: str, values: np.ndarray, precision: int) -> None:
    scaled = values * 10.0**precision
    if not np.allclose(scaled, np.round(scaled), rtol=0, atol=1e-6):
        raise ValueError(f"{name} has more than {precision} decimals")
