from __future__ import annotations

from datetime import time

from methodica.instruments.definition import MarketDefinition
from methodica.instruments.price_increments import price_increment_series
from methodica.instruments.sessions import END_OF_DAY
from methodica.instruments.sessions import TradingSessions


BINANCE_USDM_SESSIONS = TradingSessions(
    timezone="UTC",
    continuous=((time(0, 0), END_OF_DAY),),
)


def binance_usdm_trading_costs(instrument, close, *, taker_fee, slippage_ticks=0, leverage=None):
    multiplier = instrument["multiplier"]
    price_increment = price_increment_series(instrument["price_increments"], close.index)
    cost_per_contract = (
        taker_fee * close * multiplier + slippage_ticks * price_increment * multiplier
    )
    return cost_per_contract, instrument["margin_init"] if leverage is None else 1 / leverage


BINANCE_USDM_MARKET = MarketDefinition(
    sessions=BINANCE_USDM_SESSIONS,
    trading_days_per_year=365,
    trading_costs=binance_usdm_trading_costs,
)
