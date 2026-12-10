from __future__ import annotations

from decimal import Decimal

import pandas as pd

from nautilus_trader.model import BarType
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import Money
from nautilus_trader.model import StrategyId

from nautilus_bridge.actors.crypto_forecast import CryptoForecastActor
from nautilus_bridge.actors.crypto_forecast import CryptoForecastActorConfig
from nautilus_bridge.actors.crypto_volatility import CryptoVolatilityActor
from nautilus_bridge.actors.crypto_volatility import CryptoVolatilityActorConfig
from nautilus_bridge.alphas.forecast_runtime import AlphaFn
from nautilus_bridge.alphas.loader import load_volatility_model
from nautilus_bridge.alphas.session_resampling import BAR_COLUMNS
from nautilus_bridge.alphas.session_resampling import bars_per_day
from nautilus_bridge.analyzer.analyzer import analyze
from nautilus_bridge.backtest.configs import BacktestComponents
from nautilus_bridge.backtest.venue import binance_venue_config
from nautilus_bridge.instruments.derivatives.futures.binance_usdm import BINANCE_USDM_SESSIONS
from nautilus_bridge.strategies.crypto_directional import CryptoDirectionalStrategy
from nautilus_bridge.strategies.crypto_directional import CryptoDirectionalStrategyConfig


SESSIONS = BINANCE_USDM_SESSIONS
TRADING_DAYS_PER_YEAR = 365


def components(
    *,
    instrument: CryptoPerpetual,
    source_bar_type: BarType,
    source_bars: pd.DataFrame,
    book_size: str,
    strategy_id: str,
    alpha: str,
    alpha_fn: AlphaFn,
    volatility_model: str,
    horizon: int,
    risk_aversion: float,
    leverage: float,
    maker_fee: float,
    taker_fee: float,
    slippage_ticks: int = 0,
    show_tearsheet: bool = False,
) -> BacktestComponents:
    minute_bars = (
        source_bars.sort_values("ts_init", kind="stable")
        .drop_duplicates("ts_init")
        .set_index("ts_init")[list(BAR_COLUMNS)]
    )
    forecast = alpha_fn(minute_bars)
    volatility_fn = load_volatility_model(volatility_model)
    volatility_actor = CryptoVolatilityActor(
        config=CryptoVolatilityActorConfig(
            source_bar_type=source_bar_type,
            sessions=SESSIONS,
            horizon=horizon,
            volatility_model=volatility_fn,
            precomputed_volatility=volatility_fn(minute_bars, horizon),
        ),
    )
    forecast_actor = CryptoForecastActor(
        config=CryptoForecastActorConfig(
            source_bar_type=source_bar_type,
            sessions=SESSIONS,
            alpha_fn=alpha_fn,
            precomputed_forecast=forecast,
        ),
    )
    strategy = CryptoDirectionalStrategy(
        config=CryptoDirectionalStrategyConfig(
            strategy_id=StrategyId(strategy_id),
            instrument_id=instrument.id,
            bar_type=source_bar_type,
            risk_aversion=risk_aversion,
            book_size=Money.from_str(book_size).as_decimal(),
            leverage=Decimal(str(leverage)),
            taker_fee=Decimal(str(taker_fee)),
            slippage_ticks=slippage_ticks,
        ),
    )

    slippage = slippage_ticks * instrument.price_increment.as_double()
    cost_per_unit = minute_bars["close"] * taker_fee + slippage

    return BacktestComponents(
        venue=binance_venue_config(
            book_size,
            instrument.id,
            Decimal(str(leverage)),
            Decimal(str(maker_fee)),
            Decimal(str(taker_fee)),
        ),
        instrument=instrument,
        actors=[volatility_actor, forecast_actor],
        strategy=strategy,
        analyze=lambda result, engine, start, end: analyze(
            result,
            engine,
            start,
            end,
            forecast=forecast,
            close=minute_bars["close"],
            instrument_id=instrument.id,
            bars_per_day=bars_per_day("1-MINUTE", SESSIONS),
            cost_per_unit=cost_per_unit,
            alpha=alpha,
            trading_days_per_year=TRADING_DAYS_PER_YEAR,
            show_tearsheet=show_tearsheet,
        ),
    )
