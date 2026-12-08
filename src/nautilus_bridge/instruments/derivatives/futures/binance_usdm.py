from __future__ import annotations

from datetime import time

from nautilus_trader.model import Venue

from nautilus_bridge.instruments.sessions import END_OF_DAY
from nautilus_bridge.instruments.sessions import TradingSessions


VENUE = Venue("BINANCE")

BINANCE_USDM_SESSIONS = TradingSessions(
    timezone="UTC",
    continuous=((time(0, 0), END_OF_DAY),),
)
