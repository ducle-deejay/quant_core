from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from nautilus_trader.common import DataActor
from nautilus_trader.common import DataActorConfig
from nautilus_trader.model import Bar
from nautilus_trader.model import BarType
from nautilus_trader.model import CustomData

from methodica.common.loader import VolatilityModel
from methodica.common.resampling import SessionResampler
from methodica.common.resampling import TargetBarRow
from nautilus_bridge.alphas.forecast_runtime import ForecastRuntime
from nautilus_bridge.alphas.forecast_runtime import PrecomputedForecast
from nautilus_bridge.alphas.forecast_runtime import RollingForecast
from nautilus_bridge.data.catalog import bar_row
from nautilus_bridge.data.custom_data import VolatilityData
from nautilus_bridge.data.trading_days import LOOKBACK_TRADING_DAYS
from nautilus_bridge.data.trading_days import warmup_start
from nautilus_bridge.instruments.derivatives.futures.vn30f1m import VN30F1M_SESSIONS


class VN30F1MVolatilityActorConfig(DataActorConfig):
    def __init__(
        self,
        *,
        source_bar_type: BarType,
        timeframe: str,
        horizon: int,
        volatility_model: VolatilityModel,
        precomputed_volatility: pd.Series | None = None,
        **_kwargs: object,
    ) -> None:
        super().__init__()
        self.source_bar_type = source_bar_type
        self.timeframe = timeframe
        self.horizon = horizon
        self.volatility_model = volatility_model
        self.precomputed_volatility = precomputed_volatility


class VN30F1MVolatilityActor(DataActor):
    def __init__(self, config: VN30F1MVolatilityActorConfig) -> None:
        super().__init__(config)
        self.resampler = SessionResampler(config.timeframe, VN30F1M_SESSIONS)
        self.volatility_runtime: ForecastRuntime
        if config.precomputed_volatility is not None:
            self.volatility_runtime = PrecomputedForecast(config.precomputed_volatility)
        else:
            self.volatility_runtime = RollingForecast(
                lambda bars: config.volatility_model(bars, config.horizon),
                LOOKBACK_TRADING_DAYS,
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
        )
        self.request_bars(self.config.source_bar_type, start=start)

    def on_historical_bars(self, bars: Sequence[Bar]) -> None:
        target_bars: list[TargetBarRow] = []
        for bar in sorted(bars, key=lambda bar: bar.ts_init):
            target_bars.extend(self.resampler.update(bar_row(bar)))
        self.volatility_runtime.warmup(target_bars)

    def on_bar(self, bar: Bar) -> None:
        for target_bar in self.resampler.update(bar_row(bar)):
            self._publish(target_bar)

    def _publish(self, target_bar: TargetBarRow) -> None:
        volatility = self.volatility_runtime.update(target_bar)
        if volatility is None:
            return

        volatility_data = VolatilityData(
            volatility=volatility,
            ts_event=target_bar[0],
            ts_init=self.clock.timestamp_ns(),
        )
        self.publish_data(VolatilityData.TYPE, CustomData(VolatilityData.TYPE, volatility_data))
