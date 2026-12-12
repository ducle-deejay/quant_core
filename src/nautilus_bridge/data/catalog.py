from __future__ import annotations

import os
from pathlib import Path

from dotenv import find_dotenv
from dotenv import load_dotenv

from nautilus_trader.model import Bar
from nautilus_trader.model import InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog

from methodica.common.resampling import BarRow
from nautilus_bridge.instruments import SupportedInstrument


CATALOG_DIRS = {
    "HNX": "catalog",
    "BINANCE": "catalog_crypto",
}


def catalog_path(venue: str = "HNX") -> Path:
    load_dotenv(find_dotenv(usecwd=True))
    data_root = os.environ.get("DATA_ROOT")
    if not data_root:
        raise ValueError("DATA_ROOT is not set")
    if venue not in CATALOG_DIRS:
        raise ValueError(f"No catalog for venue {venue}")
    return Path(data_root) / CATALOG_DIRS[venue]


def catalog_instrument(
    catalog: ParquetDataCatalog,
    instrument_id: InstrumentId,
) -> SupportedInstrument:
    instruments = catalog.instruments(instrument_ids=[str(instrument_id)])
    if len(instruments) != 1:
        raise ValueError(
            f"Expected one {instrument_id} definition in the catalog, found {len(instruments)}"
        )
    return instruments[0]


def bar_row(bar: Bar) -> BarRow:
    return (
        bar.ts_event,
        bar.ts_init,
        bar.open.as_double(),
        bar.high.as_double(),
        bar.low.as_double(),
        bar.close.as_double(),
        bar.volume.as_double(),
    )
