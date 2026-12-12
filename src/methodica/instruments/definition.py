from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from methodica.instruments.sessions import TradingSessions


@dataclass(frozen=True)
class MarketDefinition:
    sessions: TradingSessions
    trading_days_per_year: int
    fee_basis: Literal["contract", "notional"]
