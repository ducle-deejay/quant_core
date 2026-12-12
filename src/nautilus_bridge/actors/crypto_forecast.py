from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from nautilus_trader.common import DataActor
from nautilus_trader.common import DataActorConfig
from nautilus_trader.model import Bar
from nautilus_trader.model import BarType
from nautilus_trader.model import CustomData

from methodica.common.loader import AlphaFn
from methodica.common.resampling import TargetBarRow
from methodica.instruments.sessions import TradingSessions
from nautilus_bridge.alphas.forecast_runtime import ForecastRuntime
from nautilus_bridge.alphas.forecast_runtime import PrecomputedForecast
from nautilus_bridge.alphas.forecast_runtime import RollingForecast
from nautilus_bridge.data.catalog import bar_row
from nautilus_bridge.data.custom_data import ForecastData
from nautilus_bridge.data.trading_days import LOOKBACK_TRADING_DAYS
from nautilus_bridge.data.trading_days import warmup_start


class CryptoForecastActorConfig(DataActorConfig):
    def __init__(
        self,
        *,
        source_bar_type: BarType,
        sessions: TradingSessions,
        alpha_fn: AlphaFn,
        precomputed_forecast: pd.Series | None = None,
        **_kwargs: object,
    ) -> None:
        super().__init__()
        self.source_bar_type = source_bar_type
        self.sessions = sessions
        self.alpha_fn = alpha_fn
        self.precomputed_forecast = precomputed_forecast


class CryptoForecastActor(DataActor):
    def __init__(self, config: CryptoForecastActorConfig) -> None:
        super().__init__(config)
        self.last_ts_init: int | None = None
        self.forecast_runtime: ForecastRuntime
        if config.precomputed_forecast is not None:
            self.forecast_runtime = PrecomputedForecast(config.precomputed_forecast)
        else:
            self.forecast_runtime = RollingForecast(
                config.alpha_fn, LOOKBACK_TRADING_DAYS, config.sessions.timezone
            )

    def on_start(self) -> None:
        if isinstance(self.forecast_runtime, RollingForecast):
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
        minute_bars = [
            row
            for bar in sorted(bars, key=lambda bar: bar.ts_init)
            if (row := self._minute_bar(bar))
        ]
        self.forecast_runtime.warmup(minute_bars)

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
        forecast = self.forecast_runtime.update(minute_bar)
        if forecast is None:
            return

        forecast_data = ForecastData(
            forecast=forecast,
            ts_event=minute_bar[0],
            ts_init=self.clock.timestamp_ns(),
        )
        self.publish_data(ForecastData.TYPE, CustomData(ForecastData.TYPE, forecast_data))
