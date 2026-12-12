from __future__ import annotations

from decimal import ROUND_DOWN
from decimal import ROUND_FLOOR
from decimal import ROUND_HALF_EVEN
from decimal import Decimal

from nautilus_trader.config import StrategyConfig
from nautilus_trader.core.datetime import secs_to_nanos
from nautilus_trader.model import Bar
from nautilus_trader.model import BarType
from nautilus_trader.model import CustomData
from nautilus_trader.model import InstrumentId
from nautilus_trader.model import MarginAccount
from nautilus_trader.model import OrderSide
from nautilus_trader.model import PositionClosed
from nautilus_trader.model import Price
from nautilus_trader.model import TimeInForce
from nautilus_trader.trading import Strategy

from methodica.backtest.sizing import optimal_position
from nautilus_bridge.data.custom_data import ForecastData
from nautilus_bridge.data.custom_data import VolatilityData
from nautilus_bridge.instruments.price_increments import PriceIncrements
from nautilus_bridge.instruments.price_increments import price_increment_at
from nautilus_bridge.strategies.no_trade_band import next_position


class CryptoDirectionalStrategyConfig(StrategyConfig):
    def __init__(
        self,
        *,
        instrument_id: InstrumentId,
        bar_type: BarType,
        risk_aversion: float,
        leverage: Decimal,
        taker_fee: Decimal,
        book_size: Decimal | None = None,
        slippage_ticks: int = 0,
        limit_offset_ticks: int = 1,
        order_ttl_minutes: int = 3,
        price_increments: PriceIncrements | None = None,
        **_kwargs: object,
    ) -> None:
        super().__init__()
        self.instrument_id = instrument_id
        self.bar_type = bar_type
        self.risk_aversion = risk_aversion
        self.book_size = book_size
        self.leverage = leverage
        self.taker_fee = taker_fee
        self.slippage_ticks = slippage_ticks
        self.limit_offset_ticks = limit_offset_ticks
        self.order_ttl_minutes = order_ttl_minutes
        self.price_increments = price_increments


class CryptoDirectionalStrategy(Strategy):
    def __init__(self, config: CryptoDirectionalStrategyConfig) -> None:
        super().__init__(config)
        self.instrument = None
        self.forecast: ForecastData | None = None
        self.volatility: VolatilityData | None = None
        self.target_quantity = Decimal(0)

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.config.instrument_id)
        if self.instrument is None:
            raise RuntimeError(f"Instrument {self.config.instrument_id} not found in cache")
        self.subscribe_data(ForecastData.TYPE)
        self.subscribe_data(VolatilityData.TYPE)

    def on_data(self, data: CustomData) -> None:
        if isinstance(data.data, VolatilityData):
            self.volatility = data.data
        else:
            self.forecast = data.data

        if self.forecast is None or self.volatility is None:
            return
        if self.forecast.ts_event != self.volatility.ts_event:
            return
        bar = self.cache.bar(self.config.bar_type.standard())
        if bar is None:
            self.log.error(
                f"No {self.config.bar_type} bar in cache, skipped rebalance at forecast {self.forecast.forecast}"
            )
            return

        self._rebalance(bar)

    def on_position_closed(self, event: PositionClosed) -> None:
        if self.target_quantity == 0:
            return
        bar = self.cache.bar(self.config.bar_type.standard())
        if bar is None:
            return
        self._submit_opening_order(abs(self.target_quantity), bar)

    def on_stop(self) -> None:
        self.target_quantity = Decimal(0)
        self.close_all_positions(self.config.instrument_id)

    def _rebalance(self, bar: Bar) -> None:
        price = bar.close
        current_quantity = self._current_quantity()
        current_position = self._quantity_to_position(current_quantity, price)
        target_position = next_position(
            current_position,
            optimal_position(
                self.forecast.forecast, self.volatility.volatility, self.config.risk_aversion
            ),
            self._max_deviation(price),
        )
        unclipped_quantity = self._position_to_quantity(target_position, price)
        max_quantity = self._max_quantity(price)
        self.target_quantity = max(-max_quantity, min(unclipped_quantity, max_quantity))
        target_quantity = self.target_quantity

        if target_quantity == current_quantity:
            return
        if target_quantity != unclipped_quantity:
            self.log.warning(
                f"Target {unclipped_quantity} clipped to {target_quantity} "
                f"(max {max_quantity} at {self.config.leverage}x book), forecast {self.forecast.forecast}"
            )

        is_increasing = (
            target_quantity > current_quantity >= 0 or target_quantity < current_quantity <= 0
        )
        if is_increasing:
            self._submit_opening_order(abs(target_quantity) - abs(current_quantity), bar)
            return

        is_reversing = target_quantity * current_quantity < 0
        if is_reversing or target_quantity == 0:
            reduce_quantity = abs(current_quantity)
        else:
            reduce_quantity = abs(current_quantity) - abs(target_quantity)
        close_side = OrderSide.SELL if current_quantity > 0 else OrderSide.BUY
        close_price = self._marketable_price(close_side, bar)
        self._submit_order(close_side, reduce_quantity, close_price, reduce_only=True)

    def _submit_opening_order(self, quantity_to_target: Decimal, bar: Bar) -> None:
        account = self.portfolio.account(self.config.instrument_id.venue)
        side = OrderSide.BUY if self.target_quantity > 0 else OrderSide.SELL
        price = self._marketable_price(side, bar)
        openable_quantity = self._max_openable_quantity(price, account)
        order_quantity = min(quantity_to_target, openable_quantity)
        if order_quantity < quantity_to_target:
            free_balance = account.balance_free(self.instrument.settlement_currency)
            self.log.warning(
                f"Insufficient margin: opening {order_quantity} of {quantity_to_target} needed, free balance {free_balance}"
            )
        if order_quantity <= 0:
            return
        if self._is_below_min_notional(order_quantity, price):
            return
        self._submit_order(side, order_quantity, price, reduce_only=False)

    def _submit_order(
        self, side: OrderSide, quantity: Decimal, price: Price, reduce_only: bool
    ) -> None:
        expire_time = self.clock.timestamp_ns() + secs_to_nanos(self.config.order_ttl_minutes * 60)
        order = self.order_factory.limit(
            instrument_id=self.config.instrument_id,
            order_side=side,
            quantity=self.instrument.make_qty(quantity),
            price=price,
            time_in_force=TimeInForce.GTD,
            expire_time=expire_time,
            reduce_only=reduce_only,
        )
        self.submit_order(order)

    def _current_quantity(self) -> Decimal:
        net_position = self.portfolio.net_position(self.config.instrument_id)
        return self._round_to_increment(net_position, ROUND_HALF_EVEN)

    def _quantity_to_position(self, quantity: Decimal, price: Price) -> float:
        notional = quantity * self._notional_per_quantity(price)
        return float(notional / self._book_size())

    def _position_to_quantity(self, position: float, price: Price) -> Decimal:
        notional = Decimal(str(position)) * self._book_size()
        return self._round_to_increment(notional / self._notional_per_quantity(price), ROUND_DOWN)

    def _max_quantity(self, price: Price) -> Decimal:
        unrounded_max_quantity = (
            self._book_size() * self.config.leverage / self._notional_per_quantity(price)
        )
        return self._round_to_increment(unrounded_max_quantity, ROUND_FLOOR)

    def _max_openable_quantity(self, price: Price, account: MarginAccount) -> Decimal:
        free_balance = account.balance_free(self.instrument.settlement_currency).as_decimal()
        margin_per_quantity = account.calculate_initial_margin(
            self.instrument,
            self.instrument.make_qty(1),
            price,
        ).as_decimal()
        openable_quantity = self._round_to_increment(
            free_balance / margin_per_quantity, ROUND_FLOOR
        )
        return max(openable_quantity, Decimal(0))

    def _is_below_min_notional(self, quantity: Decimal, price: Price) -> bool:
        if self.instrument.min_notional is None:
            return False
        notional = quantity * self._notional_per_quantity(price)
        return notional < self.instrument.min_notional.as_decimal()

    def _price_increment(self) -> Decimal:
        if self.config.price_increments is None:
            return self.instrument.price_increment.as_decimal()
        return price_increment_at(self.config.price_increments, self.clock.timestamp_ns())

    def _max_deviation(self, price: Price) -> float:
        slippage = self.config.slippage_ticks * self._price_increment()
        slippage_per_notional = slippage / price.as_decimal()
        cost_per_notional = self.config.taker_fee + slippage_per_notional
        variance = self.volatility.volatility**2
        return float(cost_per_notional) / (2 * self.config.risk_aversion * variance)

    def _book_size(self) -> Decimal:
        if self.config.book_size is not None:
            return self.config.book_size
        account = self.portfolio.account(self.config.instrument_id.venue)
        return account.balance_total(self.instrument.settlement_currency).as_decimal()

    def _notional_per_quantity(self, price: Price) -> Decimal:
        return price.as_decimal() * self.instrument.multiplier.as_decimal()

    def _round_to_increment(self, quantity: Decimal, rounding: str) -> Decimal:
        increment = self.instrument.size_increment.as_decimal()
        return (quantity / increment).to_integral_value(rounding=rounding) * increment

    def _marketable_price(self, side: OrderSide, bar: Bar) -> Price:
        increment = self._price_increment()
        offset = self.config.limit_offset_ticks * increment
        reference = bar.close.as_decimal()
        price = reference + offset if side == OrderSide.BUY else reference - offset
        on_grid = (price / increment).to_integral_value(rounding=ROUND_HALF_EVEN) * increment
        return Price(on_grid, self.instrument.price_precision)
