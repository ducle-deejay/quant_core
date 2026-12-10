from __future__ import annotations

from decimal import Decimal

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

