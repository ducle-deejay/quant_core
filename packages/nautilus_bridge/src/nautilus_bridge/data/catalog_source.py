from __future__ import annotations

import pandas as pd

from nautilus_trader.model import InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog

from methodica.common.resampling import bars_frame
from methodica.instruments.price_increments import PriceIncrements
from methodica.instruments.price_increments import price_increments_from
from nautilus_bridge.data.catalog import bar_row
from nautilus_bridge.data.catalog import catalog_instrument
from nautilus_bridge.data.catalog import catalog_path
from nautilus_bridge.instruments.derivatives.futures.binance_usdm import (
    BINANCE_USDM_PRICE_INCREMENTS,
)


def load_bars(instrument_id: str) -> pd.DataFrame:
    catalog = ParquetDataCatalog(
        str(catalog_path(InstrumentId.from_str(instrument_id).venue.value))
    )
    bars = catalog.query_bars([f"{instrument_id}-1-MINUTE-LAST-EXTERNAL"])
    return bars_frame(bar_row(bar) for bar in bars)


def load_instrument(instrument_id: str) -> dict[str, float | PriceIncrements]:
    instrument_id = InstrumentId.from_str(instrument_id)
    instrument = catalog_instrument(
        ParquetDataCatalog(str(catalog_path(instrument_id.venue.value))), instrument_id
    )
    return {
        "multiplier": instrument.multiplier.as_double(),
        "size_increment": instrument.size_increment.as_double(),
        "margin_init": float(instrument.margin_init),
        "price_increments": BINANCE_USDM_PRICE_INCREMENTS.get(
            instrument_id,
            price_increments_from(("1970-01-01 00:00", str(instrument.price_increment))),
        ),
    }
