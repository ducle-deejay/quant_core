from __future__ import annotations

import zipfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
from nautilus_trader.model import AggressorSide
from nautilus_trader.model import Bar
from nautilus_trader.model import BarType
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import Price
from nautilus_trader.model import Quantity
from nautilus_trader.model import TradeId
from nautilus_trader.model import TradeTick


TRADE_COLUMNS = ["id", "price", "qty", "quote_qty", "time", "is_buyer_maker"]
KLINE_COLUMNS = [
    "open_time", "open", "high", "low", "close", "volume", "close_time",
    "quote_volume", "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore",
]
CHUNK_ROWS = 500_000
NANOS_PER_MILLI = 1_000_000
ONE_MINUTE_NS = 60 * 10**9


def bar_type(instrument_id: str) -> str:
    return f"{instrument_id}-1-MINUTE-LAST-EXTERNAL"


def read_trades(path: Path) -> Iterator[pd.DataFrame]:
    """Trades in chunks that never split one timestamp, since the catalog rejects files whose intervals overlap."""
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as raw:
        has_header = raw.readline().startswith(b"id")
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as raw:
        chunks = pd.read_csv(
            raw,
            names=TRADE_COLUMNS,
            skiprows=1 if has_header else 0,
            dtype={"id": "int64", "price": "float64", "qty": "float64", "quote_qty": "float64", "time": "int64"},
            true_values=["true"],
            false_values=["false"],
            chunksize=CHUNK_ROWS,
        )
        pending: pd.DataFrame | None = None
        for chunk in chunks:
            chunk["ts_event"] = chunk["time"] * NANOS_PER_MILLI
            if pending is not None:
                chunk = pd.concat([pending, chunk], ignore_index=True)
            ts = chunk["ts_event"].to_numpy()
            earlier = np.flatnonzero(ts != ts[-1])
            cut = int(earlier[-1]) + 1 if len(earlier) else 0
            if cut:
                yield chunk.iloc[:cut]
            pending = chunk.iloc[cut:]
        if pending is not None and len(pending):
            yield pending


def read_bars(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as raw:
        has_header = raw.readline().startswith(b"open_time")
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as raw:
        bars = pd.read_csv(raw, names=KLINE_COLUMNS, skiprows=1 if has_header else 0)
    bars["ts_event"] = bars["open_time"].astype("int64") * NANOS_PER_MILLI
    return bars


def trade_ts_init(ts_event: pd.Series) -> np.ndarray:
    position = ts_event.groupby(ts_event).cumcount().to_numpy()
    if len(position) and position.max() >= NANOS_PER_MILLI:
        raise ValueError(f"{position.max() + 1} trades share one millisecond")
    return ts_event.to_numpy(dtype=np.int64) + position


def to_trade_ticks(trades: pd.DataFrame, instrument: CryptoPerpetual) -> list[TradeTick]:
    return [
        TradeTick(
            instrument.id,
            Price(price, instrument.price_precision),
            Quantity(qty, instrument.size_precision),
            AggressorSide.SELL if buyer_is_maker else AggressorSide.BUY,
            TradeId(str(trade_id)),
            ts_event,
            ts_init,
        )
        for trade_id, price, qty, buyer_is_maker, ts_event, ts_init in zip(
            trades["id"],
            trades["price"],
            trades["qty"],
            trades["is_buyer_maker"],
            trades["ts_event"],
            trade_ts_init(trades["ts_event"]),
            strict=True,
        )
    ]


def to_bars(bars: pd.DataFrame, instrument: CryptoPerpetual) -> list[Bar]:
    kind = BarType.from_str(bar_type(instrument.id.value))
    return [
        Bar(
            kind,
            Price(open_, instrument.price_precision),
            Price(high, instrument.price_precision),
            Price(low, instrument.price_precision),
            Price(close, instrument.price_precision),
            Quantity(volume, instrument.size_precision),
            ts_event,
            ts_event + ONE_MINUTE_NS,
        )
        for open_, high, low, close, volume, ts_event in zip(
            bars["open"], bars["high"], bars["low"], bars["close"], bars["volume"], bars["ts_event"], strict=True
        )
    ]
