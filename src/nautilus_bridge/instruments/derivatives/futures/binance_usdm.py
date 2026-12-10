from __future__ import annotations

from datetime import time

from nautilus_trader.model import InstrumentId
from nautilus_trader.model import Symbol
from nautilus_trader.model import Venue

from nautilus_bridge.instruments.price_increments import PriceIncrements
from nautilus_bridge.instruments.price_increments import price_increments_from
from nautilus_bridge.instruments.sessions import END_OF_DAY
from nautilus_bridge.instruments.sessions import TradingSessions


VENUE = Venue("BINANCE")
SOLUSDT_PERP_ID = InstrumentId(Symbol("SOLUSDT-PERP"), VENUE)

BINANCE_USDM_SESSIONS = TradingSessions(
    timezone="UTC",
    continuous=((time(0, 0), END_OF_DAY),),
)

BINANCE_USDM_PRICE_INCREMENTS: dict[InstrumentId, PriceIncrements] = {
    SOLUSDT_PERP_ID: price_increments_from(
        ("2020-09-14 07:00", "0.0001"),
        ("2021-05-11 03:30", "0.001"),
        ("2021-12-13 03:30", "0.01"),
        ("2022-11-09 12:00", "0.001"),
        ("2024-10-14 06:30", "0.01"),
    ),
}
