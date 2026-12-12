from __future__ import annotations

from datetime import time

from methodica.instruments.definition import MarketDefinition
from methodica.instruments.sessions import END_OF_DAY
from methodica.instruments.sessions import TradingSessions


BINANCE_USDM_SESSIONS = TradingSessions(
    timezone="UTC",
    continuous=((time(0, 0), END_OF_DAY),),
)

BINANCE_USDM_MARKET = MarketDefinition(
    sessions=BINANCE_USDM_SESSIONS, trading_days_per_year=365, fee_basis="notional"
)
