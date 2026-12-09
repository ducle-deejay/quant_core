from __future__ import annotations

from pathlib import Path

import pandas as pd

from nautilus_trader.backtest import BacktestNode
from nautilus_trader.backtest import BacktestResult
from nautilus_trader.config import BacktestDataConfig
from nautilus_trader.config import BacktestRunConfig
from nautilus_trader.config import DataCatalogConfig
from nautilus_trader.model import BarType
from nautilus_trader.model import InstrumentId
from nautilus_trader.model import Money
from nautilus_trader.model import NautilusDataType
from nautilus_trader.model import StrategyId
from nautilus_trader.persistence import ParquetDataCatalog

from nautilus_bridge.actors.forecast import ForecastActor
from nautilus_bridge.actors.forecast import ForecastActorConfig
from nautilus_bridge.alphas.session_resampling import bar_row
from nautilus_bridge.alphas.session_resampling import bars_frame
from nautilus_bridge.alphas.session_resampling import resample_by_session
from nautilus_bridge.alphas.loader import load_alpha
from nautilus_bridge.analyzer.analyzer import analyze
from nautilus_bridge.analyzer.statistics import register_statistics
from nautilus_bridge.backtest.engine import engine_config
from nautilus_bridge.backtest.sample_split import backtest_period
from nautilus_bridge.backtest.venue import venue_config
from nautilus_bridge.data.catalog import catalog_path
from nautilus_bridge.strategies.directional import DirectionalStrategy
from nautilus_bridge.strategies.directional import DirectionalStrategyConfig


def run_backtest(
    *,
    instrument_id: str,
    timeframe: str,
    start: str | None = None,
    end: str | None = None,
    book_size: str,
    commission: str,
    alpha: str,
    strategy_id: str,
    output_dir: str | None = None,
    sample: str = "IS",
    show_tearsheet: bool = False,
    single_contract_sizing: bool = False,
) -> tuple[list[BacktestResult], BacktestNode, BacktestRunConfig]:
    instrument_id = InstrumentId.from_str(instrument_id)
    catalog = str(catalog_path(instrument_id.venue.value))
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

    run_config = BacktestRunConfig(
        venues=[venue_config(instrument_id, book_size, commission)],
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

    target_bars = resample_by_session(source_bars, timeframe)
    precomputed_forecast = alpha_fn(target_bars)

    actor = ForecastActor(
        config=ForecastActorConfig(
            instrument_id=instrument_id,
            source_bar_type=source_bar_type,
            timeframe=timeframe,
            alpha_fn=alpha_fn,
            precomputed_forecast=precomputed_forecast,
        ),
    )

    strategy = DirectionalStrategy(
        config=DirectionalStrategyConfig(
            strategy_id=StrategyId(strategy_id),
            instrument_id=instrument_id,
            bar_type=source_bar_type,
            manage_gtd_expiry=True,
            single_contract_sizing=single_contract_sizing,
            book_size=Money.from_str(book_size).as_decimal(),
        ),
    )

    node = BacktestNode(configs=[run_config])
    node.build()
    register_statistics(node.get_engine_portfolio(run_config.id), start_run, end_run)
    node.add_actor(run_config.id, actor)
    node.add_strategy(run_config.id, strategy)

    results = node.run()
    analyze(
        results,
        node,
        run_config,
        forecast=precomputed_forecast,
        close=target_bars["close"],
        instrument_id=instrument_id,
        timeframe=timeframe,
        commission=commission,
        alpha=alpha,
        show_tearsheet=show_tearsheet,
    )
    if output_dir is not None:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        node.generate_positions_report(run_config.id).to_csv(Path(output_dir) / "positions.csv", index=True)

    return results, node, run_config
