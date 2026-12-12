from __future__ import annotations

from decimal import Decimal

import pandas as pd

from nautilus_trader.model import BarType
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import Money
from nautilus_trader.model import StrategyId

from methodica.common.loader import load_volatility_model
from methodica.common.resampling import BAR_COLUMNS
from methodica.common.resampling import bars_per_day
from methodica.core.forecast import forecast_bars
from methodica.instruments.binance_usdm import BINANCE_USDM_MARKET
from nautilus_bridge.actors.crypto_forecast import CryptoForecastActor
from nautilus_bridge.actors.crypto_forecast import CryptoForecastActorConfig
from nautilus_bridge.actors.crypto_volatility import CryptoVolatilityActor
from nautilus_bridge.actors.crypto_volatility import CryptoVolatilityActorConfig
from nautilus_bridge.analyzer.analyzer import analyze
from nautilus_bridge.backtest.configs import BacktestComponents
from nautilus_bridge.backtest.venue import binance_venue_config
from nautilus_bridge.instruments.derivatives.futures.binance_usdm import (
    BINANCE_USDM_PRICE_INCREMENTS,
)
from nautilus_bridge.instruments.price_increments import finest_price_increment
from nautilus_bridge.instruments.price_increments import price_increment_at
from nautilus_bridge.instruments.price_increments import price_increments_from
from nautilus_bridge.instruments.price_increments import with_price_increment
from nautilus_bridge.strategies.crypto_directional import CryptoDirectionalStrategy
from nautilus_bridge.strategies.crypto_directional import CryptoDirectionalStrategyConfig


MARKET = BINANCE_USDM_MARKET
SESSIONS = MARKET.sessions


def components(
    *,
    instrument: CryptoPerpetual,
    source_bar_type: BarType,
    source_bars: pd.DataFrame,
    book_size: str,
    strategy_id: str,
    alphas: dict[str, str],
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
    volatility_fn = load_volatility_model(volatility_model)
    bars = forecast_bars(
        source_bars,
        alphas,
        MARKET,
        "1-MINUTE",
        horizon,
        lambda bars, timeframe, horizon: volatility_fn(bars, horizon),
    )
    volatility = bars.vol
    forecast = bars.refined_forecast.set_axis(bars.index.asi8)

    price_increments = BINANCE_USDM_PRICE_INCREMENTS.get(
        instrument.id,
        price_increments_from(("1970-01-01 00:00", str(instrument.price_increment))),
    )
    volatility_actor = CryptoVolatilityActor(
        config=CryptoVolatilityActorConfig(
            source_bar_type=source_bar_type,
            sessions=SESSIONS,
            horizon=horizon,
            volatility_model=volatility_fn,
            precomputed_volatility=volatility.set_axis(bars.index.asi8),
        ),
    )
    forecast_actor = CryptoForecastActor(
        config=CryptoForecastActorConfig(
            source_bar_type=source_bar_type,
            sessions=SESSIONS,
            alpha_fn=None,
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
            price_increments=price_increments,
        ),
    )

    price_increment = pd.Series(
        [float(price_increment_at(price_increments, ts)) for ts in minute_bars.index],
        index=minute_bars.index,
    )
    cost_per_unit = minute_bars["close"] * taker_fee + slippage_ticks * price_increment

    return BacktestComponents(
        venue=binance_venue_config(
            book_size,
            instrument.id,
            Decimal(str(leverage)),
            Decimal(str(maker_fee)),
            Decimal(str(taker_fee)),
        ),
        instrument=with_price_increment(instrument, finest_price_increment(price_increments)),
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
            alpha=", ".join(alphas),
            horizon_bars=horizon,
            trading_days_per_year=MARKET.trading_days_per_year,
            show_tearsheet=show_tearsheet,
        ),
    )
