from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable
from contextlib import AbstractContextManager
from contextlib import nullcontext
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import as_completed
from dataclasses import dataclass
from dataclasses import field
from multiprocessing import Manager
from datetime import date
from datetime import timedelta
from pathlib import Path

from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.persistence import ParquetDataCatalog

from market_data.logs import fields
from market_data.logs import stage
from market_data.sources import ETLStageError
from market_data.sources.binance.extract import BARS
from market_data.sources.binance.extract import TRADES
from market_data.sources.binance.extract import DailyBar
from market_data.sources.binance.extract import archive_url
from market_data.sources.binance.extract import daily_bars
from market_data.sources.binance.extract import download
from market_data.sources.binance.extract import instrument_id
from market_data.sources.binance.extract import listing_days
from market_data.sources.binance.extract import perpetuals
from market_data.sources.binance.load import clear_day
from market_data.sources.binance.load import consolidate
from market_data.sources.binance.load import day_bounds
from market_data.sources.binance.load import stored_days
from market_data.sources.binance.load import write
from market_data.sources.binance.load import write_instruments
from market_data.sources.binance.transform import bar_type
from market_data.sources.binance.transform import read_bars
from market_data.sources.binance.transform import read_trades
from market_data.sources.binance.transform import to_bars
from market_data.sources.binance.transform import to_trade_ticks
from market_data.sources.binance.validate import daily_bar_difference
from market_data.sources.binance.validate import drop_repeated_ids
from market_data.sources.binance.validate import size_units
from market_data.sources.binance.validate import validate_bars
from market_data.sources.binance.validate import validate_trades


logger = logging.getLogger("Binance.ingest")
FIRST_DAY = date(2020, 1, 1)
PARQUET_ZSTD = 6  # ParquetDataCatalog's compression code that writes ZSTD columns
BAR_FILE_PERIOD_NS = 100 * 365 * 86_400 * 10**9  # longer than the history, so each bar type is one file
TRADE_FILE_PERIOD_NS = 86_400 * 10**9


@dataclass(frozen=True)
class Task:
    symbol: str
    dataset: str
    day: date

    def __str__(self) -> str:
        return f"{self.symbol} {self.dataset} {self.day}"


@dataclass(frozen=True)
class DayResult:
    task: Task
    rows: int | None  # None when Binance has not published the day or the day failed
    error: str | None = None
    repeated_ids: int = 0
    difference: str | None = None


@dataclass
class RunReport:
    ingested: list[DayResult] = field(default_factory=list)
    not_published: list[Task] = field(default_factory=list)
    failed: list[DayResult] = field(default_factory=list)


def raw_bar_path(raw_root: Path, symbol: str, day: date) -> Path:
    return raw_root / symbol / f"{day.isoformat()}.zip"


def days_to_ingest(
    catalog: ParquetDataCatalog, raw_root: Path, first_days: dict[str, date], start: date, end: date,
) -> list[Task]:
    tasks = []
    for symbol, first_day in first_days.items():
        days = [day for offset in range((end - start).days + 1) if (day := start + timedelta(days=offset)) >= first_day]
        trades = stored_days(catalog, TRADES, instrument_id(symbol))
        bars = stored_days(catalog, BARS, bar_type(instrument_id(symbol)))
        tasks += [Task(symbol, TRADES, day) for day in days if day not in trades]
        tasks += [
            Task(symbol, BARS, day) for day in days if day not in bars or not raw_bar_path(raw_root, symbol, day).exists()
        ]
    return tasks


def ingest(
    *,
    symbols: list[str],
    catalog_path: Path,
    raw_root: Path,
    start: date,
    end: date,
    workers: int,
    worker_setup: Callable[[], None],
) -> RunReport:
    catalog_path.mkdir(parents=True, exist_ok=True)
    catalog = ParquetDataCatalog(str(catalog_path), compression=PARQUET_ZSTD)
    written = write_instruments(catalog, perpetuals(symbols))
    if written:
        logger.info("instruments written %s", fields(instruments=",".join(item.id.value for item in written)))
    listed = listing_days(symbols)
    tasks = days_to_ingest(catalog, raw_root, {symbol: max(FIRST_DAY, listed[symbol]) for symbol in symbols}, start, end)
    logger.info("planned %s", fields(start=start, end=end, tasks=len(tasks), workers=workers))
    trade_days: dict[str, list[date]] = {}
    for task in tasks:
        if task.dataset == TRADES:
            trade_days.setdefault(task.symbol, []).append(task.day)
    references = {symbol: daily_bars(symbol, min(days), max(days)) for symbol, days in trade_days.items()}

    report = RunReport()
    with Manager() as manager, ProcessPoolExecutor(max_workers=workers, initializer=worker_setup) as pool:
        # Rewriting a day splits the files spanning it, so two writers on one file lose rows
        writers = {(task.symbol, task.dataset): manager.Lock() for task in tasks}
        futures = {
            pool.submit(
                run_day,
                task,
                catalog_path,
                raw_root,
                references.get(task.symbol, {}).get(task.day),
                writers[(task.symbol, task.dataset)],
            ): task
            for task in tasks
        }
        for future in as_completed(futures):
            task = futures[future]
            result = future.result()
            if result.error:
                report.failed.append(result)
                continue
            if result.rows is None:
                report.not_published.append(task)
                logger.info("not published %s", fields(task=task))
                continue
            report.ingested.append(result)
            if result.difference:
                logger.warning("differs from Binance daily bar %s", fields(task=task, difference=result.difference))
            logger.info("progress %s", fields(done=len(report.ingested), tasks=len(tasks)))

    touched: dict[tuple[str, str], list[date]] = {}
    for result in report.ingested:
        touched.setdefault((result.task.symbol, result.task.dataset), []).append(result.task.day)
    if touched:
        with stage("Catalog", "consolidate", end):
            for (symbol, dataset), days in sorted(touched.items()):
                if dataset == BARS:
                    consolidate(catalog, BARS, bar_type(instrument_id(symbol)), BAR_FILE_PERIOD_NS, None, None)
                else:
                    consolidate(catalog, TRADES, instrument_id(symbol), TRADE_FILE_PERIOD_NS, min(days), max(days))
    return report


def run_day(
    task: Task,
    catalog_path: Path,
    raw_root: Path,
    daily_bar: DailyBar | None,
    writer: AbstractContextManager = nullcontext(),
) -> DayResult:
    try:
        return _run_day(task, catalog_path, raw_root, daily_bar, writer)
    except Exception as error:
        if not isinstance(error, ETLStageError):
            logger.exception("failed %s", fields(task=task, error=f"{type(error).__name__}: {error}"))
        return DayResult(task, None, error=str(error))


def _run_day(
    task: Task, catalog_path: Path, raw_root: Path, daily_bar: DailyBar | None, writer: AbstractContextManager,
) -> DayResult:
    catalog = ParquetDataCatalog(str(catalog_path), compression=PARQUET_ZSTD)
    instrument = catalog.instruments(instrument_ids=[instrument_id(task.symbol)])[-1]
    source = f"Binance.{task.symbol}.{task.dataset}"
    url = archive_url(task.dataset, task.symbol, task.day)
    if task.dataset == BARS:
        raw = raw_bar_path(raw_root, task.symbol, task.day)
        with stage(source, "extract", task.day):
            path = raw if raw.exists() else download(url, raw)
        if path is None:
            return DayResult(task, None)
        with writer, stage(source, "load", task.day) as details:
            details["rows"] = load_bars(catalog, catalog_path, path, instrument, task.day)
        return DayResult(task, details["rows"])
    with tempfile.TemporaryDirectory() as temporary:
        with stage(source, "extract", task.day):
            path = download(url, Path(temporary) / url.rsplit("/", 1)[1])
        if path is None:
            return DayResult(task, None)
        with writer, stage(source, "load", task.day) as details:
            rows, repeated, units = load_trades(catalog, catalog_path, path, instrument, task.day)
            details.update(rows=rows, repeated_ids_dropped=repeated)
    return DayResult(
        task, rows, repeated_ids=repeated, difference=daily_bar_difference(rows, units, daily_bar, instrument.size_precision),
    )


def load_bars(catalog: ParquetDataCatalog, catalog_path: Path, path: Path, instrument: CryptoPerpetual, day: date) -> int:
    bars = read_bars(path)
    validate_bars(bars, *day_bounds(day), instrument.price_precision, instrument.size_precision)
    clear_day(catalog, BARS, bar_type(instrument.id.value), day)
    rows = write(catalog, catalog_path, to_bars(bars, instrument))
    if rows != len(bars):
        raise ValueError(f"catalog holds {rows} of {len(bars)} bars")
    return rows


def load_trades(
    catalog: ParquetDataCatalog, catalog_path: Path, path: Path, instrument: CryptoPerpetual, day: date,
) -> tuple[int, int, int]:
    identifier = instrument.id.value
    start, end = day_bounds(day)
    clear_day(catalog, TRADES, identifier, day)
    try:
        previous_id = previous_ts = None
        validated = stored = repeated = units = 0
        for chunk in read_trades(path):
            chunk, dropped = drop_repeated_ids(chunk, previous_id)
            repeated += dropped
            if chunk.empty:
                continue
            validate_trades(chunk, previous_id, previous_ts, start, end, instrument.price_precision, instrument.size_precision)
            stored += write(catalog, catalog_path, to_trade_ticks(chunk, instrument))
            validated += len(chunk)
            units += size_units(chunk["qty"].to_numpy(), instrument.size_precision)
            previous_id, previous_ts = int(chunk["id"].iloc[-1]), int(chunk["ts_event"].iloc[-1])
        if stored != validated:
            raise ValueError(f"catalog holds {stored} of {validated} trades")
        return validated, repeated, units
    except Exception:
        clear_day(catalog, TRADES, identifier, day)
        raise
