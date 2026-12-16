from __future__ import annotations

from decimal import Decimal

import pandas as pd

from nautilus_trader.model import Bar
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import Price


def with_price_increment(instrument: CryptoPerpetual, price_increment: Decimal) -> CryptoPerpetual:
    definition = instrument.to_dict()
    definition["price_increment"] = str(price_increment)
    return CryptoPerpetual.from_dict(definition)


def require_bar_prices_on_increment(bars: list[Bar], price_increment: Price) -> None:
    off_increment = [bar for bar in bars if not _is_on_increment(bar, price_increment)]
    if off_increment:
        first = off_increment[0]
        raise ValueError(
            f"{len(off_increment)} bars have prices off the price increment {price_increment}, "
            f"first at {pd.Timestamp(first.ts_init, tz='UTC')}; "
            f"the price increment history of {first.bar_type.instrument_id} is missing"
        )


def _is_on_increment(bar: Bar, price_increment: Price) -> bool:
    prices = (bar.open, bar.high, bar.low, bar.close)
    return all(price.raw % price_increment.raw == 0 for price in prices)
