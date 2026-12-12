from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from nautilus_trader.backtest import BacktestEngine
from nautilus_trader.backtest import BacktestResult
from nautilus_trader.model import BarType
from nautilus_trader.model import InstrumentId
from nautilus_trader.persistence import ParquetDataCatalog

from methodica.common.dataset import load_market
from methodica.common.resampling import bars_frame
from methodica.common.sample_split import backtest_period
from nautilus_bridge.analyzer.statistics import register_statistics
from nautilus_bridge.backtest.configs import crypto
from nautilus_bridge.backtest.configs import vn30f1m
from nautilus_bridge.backtest.engine import engine_config
from nautilus_bridge.backtest.venue import add_venue
from nautilus_bridge.data.catalog import bar_row
from nautilus_bridge.data.catalog import catalog_instrument
from nautilus_bridge.data.catalog import catalog_path
from nautilus_bridge.instruments.price_increments import require_bar_prices_on_increment


BACKTEST_CONFIGS = {
    "HNX": vn30f1m,
    "BINANCE": crypto,
}


def run_backtest(
    *,
    instrument_id: str,
    start: str | None = None,
    end: str | None = None,
    book_size: str,
    alphas: dict[str, str],
    strategy_id: str,
    output_dir: str | None = None,
    sample: str = "IS",
    **market_params: Any,
) -> tuple[BacktestResult, BacktestEngine]:
    instrument_id = InstrumentId.from_str(instrument_id)
    venue = instrument_id.venue.value
    if venue not in BACKTEST_CONFIGS:
        raise ValueError(f"No backtest config for venue {venue}")
    market = BACKTEST_CONFIGS[venue]
    catalog_dir = str(catalog_path(venue))
    catalog = ParquetDataCatalog(catalog_dir)
    source_bar_type = BarType.from_str(f"{instrument_id}-1-MINUTE-LAST-EXTERNAL")

    bars = catalog.query_bars([str(source_bar_type)])
    source_bars = bars_frame(bar_row(bar) for bar in bars)
    start_run, end_run = backtest_period(
        start=start,
        end=end,
        sample=sample,
        data_start=pd.Timestamp(source_bars["ts_init"].min(), tz="UTC"),
        data_end=pd.Timestamp(source_bars["ts_init"].max(), tz="UTC"),
    )

    components = market.components(
        instrument=catalog_instrument(catalog, instrument_id),
        source_bar_type=source_bar_type,
        source_bars=source_bars,
        book_size=book_size,
        strategy_id=strategy_id,
        alphas=alphas,
        **market_params,
    )

    require_bar_prices_on_increment(bars, components.instrument.price_increment)

    engine = BacktestEngine(engine_config(catalog_dir, output_dir))
    add_venue(engine, components.venue)
    engine.add_instrument(components.instrument)
    trading_days_per_year = load_market(str(instrument_id)).trading_days_per_year
    register_statistics(engine.portfolio, start_run, end_run, trading_days_per_year)
    engine.add_data(bars)
    for actor in components.actors:
        engine.add_actor(actor)
    engine.add_strategy(components.strategy)

    engine.run(start=start_run.value, end=end_run.value)
    result = engine.get_result()

    if components.analyze is not None:
        components.analyze(result, engine, start_run, end_run)
    if output_dir is not None:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        engine.generate_positions_report().to_csv(Path(output_dir) / "positions.csv", index=True)

    return result, engine
