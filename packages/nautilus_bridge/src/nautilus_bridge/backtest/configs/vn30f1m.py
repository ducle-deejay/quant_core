from __future__ import annotations

import pandas as pd

from nautilus_trader.model import BarType
from nautilus_trader.model import Money
from nautilus_trader.model import PerpetualContract
from nautilus_trader.model import StrategyId

from methodica.common.loader import load_volatility_model
from methodica.common.resampling import bars_per_day
from methodica.core.forecast import forecast_bars
from methodica.instruments.vn30f1m import VN30F1M_MARKET
from nautilus_bridge.actors.vn30f1m_forecast import VN30F1MForecastActor
from nautilus_bridge.actors.vn30f1m_forecast import VN30F1MForecastActorConfig
from nautilus_bridge.actors.vn30f1m_volatility import VN30F1MVolatilityActor
from nautilus_bridge.actors.vn30f1m_volatility import VN30F1MVolatilityActorConfig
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
    alphas: dict[str, str],
    timeframe: str,
    commission: str,
    volatility_model: str,
    horizon: int,
    risk_aversion: float,
    single_contract_sizing: bool = False,
    show_tearsheet: bool = False,
) -> BacktestComponents:
    volatility_fn = load_volatility_model(volatility_model)
    bars = forecast_bars(
        source_bars,
        alphas,
        VN30F1M_MARKET,
        timeframe,
        horizon,
        lambda bars, timeframe, horizon: volatility_fn(bars, horizon),
    )
    forecast = bars.refined_forecast.set_axis(bars.index.asi8)

    volatility_actor = VN30F1MVolatilityActor(
        config=VN30F1MVolatilityActorConfig(
            source_bar_type=source_bar_type,
            timeframe=timeframe,
            horizon=horizon,
            volatility_model=volatility_fn,
            precomputed_volatility=bars.vol.set_axis(bars.index.asi8),
        ),
    )
    actor = VN30F1MForecastActor(
        config=VN30F1MForecastActorConfig(
            instrument_id=instrument.id,
            source_bar_type=source_bar_type,
            timeframe=timeframe,
            alpha_fn=None,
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
            risk_aversion=risk_aversion,
            book_size=Money.from_str(book_size).as_decimal(),
        ),
    )
    return BacktestComponents(
        venue=hnx_venue_config(book_size, commission),
        instrument=instrument,
        actors=[volatility_actor, actor],
        strategy=strategy,
        analyze=lambda result, engine, start, end: analyze(
            result,
            engine,
            start,
            end,
            forecast=forecast,
            close=bars["close"].set_axis(bars.index.asi8),
            instrument_id=instrument.id,
            bars_per_day=bars_per_day(timeframe, SESSIONS),
            cost_per_unit=Money.from_str(commission).as_double(),
            alpha=", ".join(alphas),
            horizon_bars=horizon,
            show_tearsheet=show_tearsheet,
        ),
    )
