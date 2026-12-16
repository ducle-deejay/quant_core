from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from methodica.instruments.sessions import TradingSessions


@dataclass(frozen=True)
class MarketDefinition:
    sessions: TradingSessions
    trading_days_per_year: int
    # (instrument, close, **market_params) -> (cost_per_contract, margin_init)
    trading_costs: Callable
