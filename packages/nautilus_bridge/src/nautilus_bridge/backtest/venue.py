from __future__ import annotations

from decimal import Decimal

from nautilus_trader.backtest import BacktestEngine
from nautilus_trader.config import BacktestVenueConfig
from nautilus_trader.execution import MakerTakerFeeModel
from nautilus_trader.execution import PerContractFeeModel
from nautilus_trader.model import AccountType
from nautilus_trader.model import BookType
from nautilus_trader.model import InstrumentId
from nautilus_trader.model import LeveragedMarginModel
from nautilus_trader.model import Money
from nautilus_trader.model import OmsType
from nautilus_trader.model import StandardMarginModel
from nautilus_trader.model import Venue


def hnx_venue_config(book_size: str, commission: str) -> BacktestVenueConfig:
    return BacktestVenueConfig(
        name="HNX",
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        book_type=BookType.L1_MBP,
        bar_execution=True,
        starting_balances=[book_size],
        margin_model=StandardMarginModel(),
        fee_model=PerContractFeeModel(Money.from_str(commission)),
    )


def binance_venue_config(
    book_size: str,
    instrument_id: InstrumentId,
    leverage: Decimal,
    maker_fee: Decimal,
    taker_fee: Decimal,
) -> BacktestVenueConfig:
    return BacktestVenueConfig(
        name="BINANCE",
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        book_type=BookType.L1_MBP,
        bar_execution=True,
        starting_balances=[book_size],
        margin_model=LeveragedMarginModel(),
        leverages={instrument_id: leverage},
        fee_model=MakerTakerFeeModel(maker_fee, taker_fee),
    )


def add_venue(engine: BacktestEngine, config: BacktestVenueConfig) -> None:
    engine.add_venue(
        venue=Venue(config.name),
        oms_type=config.oms_type,
        account_type=config.account_type,
        starting_balances=[Money.from_str(balance) for balance in config.starting_balances],
        base_currency=config.base_currency,
        default_leverage=config.default_leverage,
        leverages=config.leverages,
        fill_model=config.fill_model,
        fee_model=config.fee_model,
        margin_model=config.margin_model,
        latency_model=config.latency_model,
        modules=config.modules,
        book_type=config.book_type,
        routing=config.routing,
        reject_stop_orders=config.reject_stop_orders,
        support_gtd_orders=config.support_gtd_orders,
        support_contingent_orders=config.support_contingent_orders,
        use_position_ids=config.use_position_ids,
        use_random_ids=config.use_random_ids,
        use_reduce_only=config.use_reduce_only,
        use_market_order_acks=config.use_market_order_acks,
        bar_execution=config.bar_execution,
        bar_adaptive_high_low_ordering=config.bar_adaptive_high_low_ordering,
        trade_execution=config.trade_execution,
        liquidity_consumption=config.liquidity_consumption,
        queue_position=config.queue_position,
        allow_cash_borrowing=config.allow_cash_borrowing,
        frozen_account=config.frozen_account,
        oto_trigger_mode=config.oto_trigger_mode,
        price_protection_points=config.price_protection_points,
        liquidation_enabled=config.liquidation_enabled,
        liquidation_trigger_ratio=config.liquidation_trigger_ratio,
        liquidation_cancel_open_orders=config.liquidation_cancel_open_orders,
        order_priority_reset_policy=config.order_priority_reset_policy,
    )
