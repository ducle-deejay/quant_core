from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from nautilus_trader.backtest import BacktestNode
from nautilus_trader.backtest import BacktestResult
from nautilus_trader.config import BacktestDataConfig
from nautilus_trader.config import BacktestRunConfig
from nautilus_trader.config import DataCatalogConfig
from nautilus_trader.model import BarType
from nautilus_trader.model import InstrumentId
from nautilus_trader.model import NautilusDataType
from nautilus_trader.persistence import ParquetDataCatalog

from nautilus_bridge.alphas.session_resampling import bar_row
from nautilus_bridge.alphas.session_resampling import bars_frame
from nautilus_bridge.alphas.loader import load_alpha
from nautilus_bridge.analyzer.statistics import register_statistics
from nautilus_bridge.backtest.configs import crypto
from nautilus_bridge.backtest.configs import vn30f1m
from nautilus_bridge.backtest.engine import engine_config
from nautilus_bridge.backtest.sample_split import backtest_period
from nautilus_bridge.data.catalog import catalog_path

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
    alpha: str,
    strategy_id: str,
    output_dir: str | None = None,
    sample: str = "IS",
    **market_params: Any,
) -> tuple[list[BacktestResult], BacktestNode, BacktestRunConfig]:
    instrument_id = InstrumentId.from_str(instrument_id)
    venue = instrument_id.venue.value
    if venue not in BACKTEST_CONFIGS:
        raise ValueError(f"No backtest config for venue {venue}")
    market = BACKTEST_CONFIGS[venue]
    catalog = str(catalog_path(venue))
    source_bar_type = BarType.from_str(f"{instrument_id}-1-MINUTE-LAST-EXTERNAL")
    alpha_fn = load_alpha(alpha)

    source_bars = bars_frame(
        bar_row(bar)
        for bar in ParquetDataCatalog(catalog).query_bars([str(source_bar_type)])
    )
    start_run, end_run = backtest_period(
        start=start,
        end=end,
        sample=sample,
        data_start=pd.Timestamp(source_bars["ts_init"].min(), tz="UTC"),
        data_end=pd.Timestamp(source_bars["ts_init"].max(), tz="UTC"),
    )

    components = market.components(
        instrument_id=instrument_id,
        source_bar_type=source_bar_type,
        source_bars=source_bars,
        book_size=book_size,
        strategy_id=strategy_id,
        alpha=alpha,
        alpha_fn=alpha_fn,
        **market_params,
    )

    run_config = BacktestRunConfig(
        venues=[components.venue],
        data=[
            BacktestDataConfig(
                data_type=NautilusDataType.Bar,
                catalog=DataCatalogConfig(catalog),
                bar_types=[str(source_bar_type)],
            ),
        ],
        engine=engine_config(catalog, output_dir),
        start=start_run,
        end=end_run,
        dispose_on_completion=False,
    )

    node = BacktestNode(configs=[run_config])
    node.build()
    register_statistics(node.get_engine_portfolio(run_config.id), start_run, end_run)
    for actor in components.actors:
        node.add_actor(run_config.id, actor)
    node.add_strategy(run_config.id, components.strategy)

    results = node.run()
    if components.analyze is not None:
        components.analyze(results, node, run_config)
    if output_dir is not None:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        node.generate_positions_report(run_config.id).to_csv(Path(output_dir) / "positions.csv", index=True)

    return results, node, run_config
