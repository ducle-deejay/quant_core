from dataclasses import dataclass

from nautilus_trader.model import DataType


@dataclass(frozen=True)
class ForecastData:
    TYPE = DataType("ForecastData")

    forecast: float  # In [-1, 1]: +1 is long full book, -1 is short full book
    ts_event: int
    ts_init: int


@dataclass(frozen=True)
class VolatilityData:
    TYPE = DataType("VolatilityData")

    volatility: float
    ts_event: int
    ts_init: int

from nautilus_trader.model import register_custom_data_class