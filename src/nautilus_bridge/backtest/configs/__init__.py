from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from nautilus_trader.backtest import BacktestEngine
from nautilus_trader.backtest import BacktestResult
from nautilus_trader.common import DataActor
from nautilus_trader.config import BacktestVenueConfig
from nautilus_trader.trading import Strategy

from nautilus_bridge.instruments import SupportedInstrument


Analyze = Callable[[BacktestResult, BacktestEngine, pd.Timestamp, pd.Timestamp], None]


@dataclass(frozen=True)
class BacktestComponents:
    venue: BacktestVenueConfig
    instrument: SupportedInstrument
    actors: list[DataActor]
    strategy: Strategy
    analyze: Analyze | None = None
