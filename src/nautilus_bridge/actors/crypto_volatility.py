from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from nautilus_trader.common import DataActor
from nautilus_trader.common import DataActorConfig
from nautilus_trader.model import Bar
from nautilus_trader.model import BarType
from nautilus_trader.model import CustomData

from nautilus_bridge.alphas.forecast_runtime import ForecastRuntime
from nautilus_bridge.alphas.forecast_runtime import PrecomputedForecast
from nautilus_bridge.alphas.forecast_runtime import RollingForecast
from nautilus_bridge.alphas.forecast_runtime import VolatilityModel
from nautilus_bridge.alphas.session_resampling import TargetBarRow
from nautilus_bridge.alphas.session_resampling import bar_row
from nautilus_bridge.data.custom_data import VolatilityData
from nautilus_bridge.data.trading_days import LOOKBACK_TRADING_DAYS
from nautilus_bridge.data.trading_days import warmup_start
from nautilus_bridge.instruments.sessions import TradingSessions


class CryptoVolatilityActorConfig(DataActorConfig):
    def __init__(
        self,
        *,
        source_bar_type: BarType,
        sessions: TradingSessions,
        horizon: int,
        volatility_model: VolatilityModel,
        precomputed_volatility: pd.Series | None = None,
        **_kwargs: object,
    ) -> None:
        super().__init__()
        self.source_bar_type = source_bar_type
        self.sessions = sessions
        self.horizon = horizon
        self.volatility_model = volatility_model
        self.precomputed_volatility = precomputed_volatility


class CryptoVolatilityActor(DataActor):

    def __init__(self, config: CryptoVolatilityActorConfig) -> None:
        super().__init__(config)
        self.last_ts_init: int | None = None
        self.volatility_runtime: ForecastRuntime
        if config.precomputed_volatility is not None:
            self.volatility_runtime = PrecomputedForecast(config.precomputed_volatility)
        else:
            self.volatility_runtime = RollingForecast(
                lambda bars: config.volatility_model(bars, config.horizon),
                LOOKBACK_TRADING_DAYS,
                config.sessions.timezone,
            )

    def on_start(self) -> None:
        if isinstance(self.volatility_runtime, RollingForecast):
            self._request_warmup()
        self.subscribe_bars(self.config.source_bar_type)

    def _request_warmup(self) -> None:
        start = warmup_start(
            self.config.source_bar_type,
            self.clock.utc_now(),
            LOOKBACK_TRADING_DAYS,
            self.config.sessions.timezone,
        )
        self.request_bars(self.config.source_bar_type, start=start)

    def on_historical_bars(self, bars: Sequence[Bar]) -> None:
        minute_bars = [row for bar in sorted(bars, key=lambda bar: bar.ts_init) if (row := self._minute_bar(bar))]
        self.volatility_runtime.warmup(minute_bars)

    def on_bar(self, bar: Bar) -> None:
        minute_bar = self._minute_bar(bar)
        if minute_bar is not None:
            self._publish(minute_bar)

    def _minute_bar(self, bar: Bar) -> TargetBarRow | None:
        if self.last_ts_init is not None and bar.ts_init <= self.last_ts_init:
            return None
        self.last_ts_init = bar.ts_init
        return bar_row(bar)[1:]

    def _publish(self, minute_bar: TargetBarRow) -> None:
        volatility = self.volatility_runtime.update(minute_bar)
        if volatility is None:
            return

        volatility_data = VolatilityData(
            volatility=volatility,
            ts_event=minute_bar[0],
            ts_init=self.clock.timestamp_ns(),
        )
        self.publish_data(VolatilityData.TYPE, CustomData(VolatilityData.TYPE, volatility_data))
