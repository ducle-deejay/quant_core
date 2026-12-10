from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from nautilus_trader.backtest import BacktestNode
from nautilus_trader.backtest import BacktestResult
from nautilus_trader.common import DataActor
from nautilus_trader.config import BacktestRunConfig
from nautilus_trader.config import BacktestVenueConfig
from nautilus_trader.trading import Strategy


@dataclass(frozen=True)
class BacktestComponents:
    venue: BacktestVenueConfig
    actors: list[DataActor]
    strategy: Strategy
    analyze: Callable[[list[BacktestResult], BacktestNode, BacktestRunConfig], None] | None = None
