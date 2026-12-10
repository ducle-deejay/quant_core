from __future__ import annotations

import pandas as pd

from nautilus_trader.model import BarType
from nautilus_trader.model import Money
from nautilus_trader.model import PerpetualContract
from nautilus_trader.model import StrategyId

from nautilus_bridge.actors.forecast import ForecastActor
from nautilus_bridge.actors.forecast import ForecastActorConfig
from nautilus_bridge.alphas.forecast_runtime import AlphaFn
from nautilus_bridge.alphas.session_resampling import bars_per_day
from nautilus_bridge.alphas.session_resampling import resample_by_session
from nautilus_bridge.analyzer.analyzer import analyze
from nautilus_bridge.backtest.configs import BacktestComponents
from nautilus_bridge.backtest.venue import hnx_venue_config
from nautilus_bridge.instruments.derivatives.futures.vn30f1m import VN30F1M_SESSIONS
from nautilus_bridge.strategies.directional import DirectionalStrategy
from nautilus_bridge.strategies.directional import DirectionalStrategyConfig


SESSIONS = VN30F1M_SESSIONS


def components(
    *,
    instrument: PerpetualContract,
    source_bar_type: BarType,
    source_bars: pd.DataFrame,
    book_size: str,
    strategy_id: str,
    alpha: str,
    alpha_fn: AlphaFn,
    timeframe: str,
    commission: str,
    single_contract_sizing: bool = False,
    show_tearsheet: bool = False,
) -> BacktestComponents:
    target_bars = resample_by_session(source_bars, timeframe, SESSIONS)
    forecast = alpha_fn(target_bars)
    actor = ForecastActor(
        config=ForecastActorConfig(
            instrument_id=instrument.id,
            source_bar_type=source_bar_type,
            timeframe=timeframe,
            alpha_fn=alpha_fn,
            precomputed_forecast=forecast,
        ),
    )
    strategy = DirectionalStrategy(
        config=DirectionalStrategyConfig(
            strategy_id=StrategyId(strategy_id),
            instrument_id=instrument.id,
            bar_type=source_bar_type,
            manage_gtd_expiry=True,
            single_contract_sizing=single_contract_sizing,
            book_size=Money.from_str(book_size).as_decimal(),
        ),
    )
    return BacktestComponents(
        venue=hnx_venue_config(book_size, commission),
        instrument=instrument,
        actors=[actor],
        strategy=strategy,
        analyze=lambda result, engine, start, end: analyze(
            result,
            engine,
            start,
            end,
            forecast=forecast,
            close=target_bars["close"],
            instrument_id=instrument.id,
            bars_per_day=bars_per_day(timeframe, SESSIONS),
            cost_per_unit=Money.from_str(commission).as_double(),
            alpha=alpha,
            show_tearsheet=show_tearsheet,
        ),
    )
