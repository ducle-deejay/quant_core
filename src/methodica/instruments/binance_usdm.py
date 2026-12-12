from __future__ import annotations

from datetime import time

from methodica.instruments.sessions import END_OF_DAY
from methodica.instruments.sessions import TradingSessions


BINANCE_USDM_SESSIONS = TradingSessions(
    timezone="UTC",
    continuous=((time(0, 0), END_OF_DAY),),
)
