from __future__ import annotations

from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from nautilus_trader.model import Bar
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import NautilusDataType
from nautilus_trader.model import TradeTick
from nautilus_trader.persistence import ParquetDataCatalog

from market_data.sources.binance.extract import BARS
from market_data.sources.binance.extract import TRADES


NANOS_PER_DAY = 86_400 * 10**9
ONE_MINUTE_NS = 60 * 10**9
DATA_TYPES = {BARS: NautilusDataType.Bar, TRADES: NautilusDataType.TradeTick}


def write_instruments(catalog: ParquetDataCatalog, instruments: list[CryptoPerpetual]) -> list[CryptoPerpetual]:
    stored: dict[str, list[dict[str, Any]]] = {}
    for instrument in catalog.instruments(instrument_ids=[instrument.id.value for instrument in instruments]):
        stored.setdefault(instrument.id.value, []).append(_definition(instrument))
    changed = [
        instrument for instrument in instruments if _definition(instrument) not in stored.get(instrument.id.value, [])
    ]
    if changed:
        catalog.write_instruments(changed)
    return changed


def day_bounds(day: date) -> tuple[int, int]:
    return _epoch_nanos(day), _epoch_nanos(day + timedelta(days=1))


def day_window(dataset: str, day: date) -> tuple[int, int]:
    start, end = day_bounds(day)
    if dataset == BARS:
        return start + ONE_MINUTE_NS, end
    return start, end - 1


def clear_day(catalog: ParquetDataCatalog, dataset: str, identifier: str, day: date) -> None:
    catalog.delete_data_range(DATA_TYPES[dataset], identifier, *day_window(dataset, day))


def write(catalog: ParquetDataCatalog, catalog_path: Path, records: list[TradeTick] | list[Bar]) -> int:
    writer = catalog.write_bars if isinstance(records[0], Bar) else catalog.write_trades
    return pq.ParquetFile(catalog_path / writer(records)).metadata.num_rows


def stored_days(catalog: ParquetDataCatalog, dataset: str, identifier: str) -> set[date]:
    shift = ONE_MINUTE_NS if dataset == BARS else 0
    days: set[date] = set()
    for first, last in catalog.get_intervals(DATA_TYPES[dataset], identifier):
        day = _day(first - shift)
        while day <= _day(last - shift):
            days.add(day)
            day += timedelta(days=1)
    return days


def consolidate(
    catalog: ParquetDataCatalog, dataset: str, identifier: str, period_nanos: int, start: date | None, end: date | None,
) -> None:
    catalog.consolidate_data_by_period(
        data_type=DATA_TYPES[dataset],
        identifier=identifier,
        period_nanos=period_nanos,
        start=day_window(dataset, start)[0] if start else None,
        end=day_window(dataset, end)[1] if end else None,
        ensure_contiguous_files=False,
    )


def _definition(instrument: CryptoPerpetual) -> dict[str, Any]:
    definition = dict(instrument.to_dict())
    definition.pop("ts_event", None)
    definition.pop("ts_init", None)
    return definition


def _epoch_nanos(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) * 10**9


def _day(ts: int) -> date:
    return datetime.fromtimestamp(ts // NANOS_PER_DAY * 86_400, UTC).date()

