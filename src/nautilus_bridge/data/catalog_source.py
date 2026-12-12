from __future__ import annotations

import pandas as pd

from nautilus_trader.model import InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog

from methodica.common.resampling import bars_frame
from nautilus_bridge.data.catalog import bar_row
from nautilus_bridge.data.catalog import catalog_instrument
from nautilus_bridge.data.catalog import catalog_path


def load_bars(instrument_id: str) -> pd.DataFrame:
    catalog = ParquetDataCatalog(
        str(catalog_path(InstrumentId.from_str(instrument_id).venue.value))
    )
    bars = catalog.query_bars([f"{instrument_id}-1-MINUTE-LAST-EXTERNAL"])
    return bars_frame(bar_row(bar) for bar in bars)


def load_instrument(instrument_id: str) -> dict[str, float]:
    instrument_id = InstrumentId.from_str(instrument_id)
    instrument = catalog_instrument(
        ParquetDataCatalog(str(catalog_path(instrument_id.venue.value))), instrument_id
    )
    return {
        "multiplier": instrument.multiplier.as_double(),
        "size_increment": instrument.size_increment.as_double(),
        "margin_init": float(instrument.margin_init),
    }
