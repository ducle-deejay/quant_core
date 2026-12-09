from __future__ import annotations

import itertools
import zipfile
from datetime import UTC
from datetime import date
from datetime import datetime

import pandas as pd
import pytest
from nautilus_trader.model import AggressorSide
from nautilus_trader.model import Bar
from nautilus_trader.model import BarType
from nautilus_trader.model import CryptoPerpetual
from nautilus_trader.model import NautilusDataType
from nautilus_trader.model import TradeId
from nautilus_trader.model import TradeTick
from nautilus_trader.persistence import ParquetDataCatalog

from market_data.sources.binance.extract import BARS
from market_data.sources.binance.extract import TRADES
from market_data.sources.binance.load import day_bounds
from market_data.sources.binance.pipeline import Task
from market_data.sources.binance.pipeline import days_to_ingest
from market_data.sources.binance.pipeline import raw_bar_path
from market_data.sources.binance.pipeline import run_day
from market_data.sources.binance.transform import bar_type
from market_data.sources.binance.transform import to_bars
from market_data.sources.binance.transform import to_trade_ticks
from market_data.sources.binance.transform import trade_ts_init
from market_data.sources.binance.validate import drop_repeated_ids
from market_data.sources.binance.validate import validate_trades


INSTRUMENT = CryptoPerpetual.from_dict(
    {
        "type": "CryptoPerpetual", "id": "XRPUSDT-PERP.BINANCE", "raw_symbol": "XRPUSDT",
        "base_currency": "XRP", "quote_currency": "USDT", "settlement_currency": "USDT", "is_inverse": False,
        "price_precision": 4, "size_precision": 1, "price_increment": "0.0001", "size_increment": "0.1",
        "maker_fee": "0.0002", "taker_fee": "0.0005", "margin_init": "0.1", "margin_maint": "0.1", "info": {},
        "ts_event": 0, "ts_init": 0, "multiplier": "1", "lot_size": "0.1", "max_quantity": "10000000",
        "min_quantity": "0.1", "max_notional": None, "min_notional": "5.00000000 USDT", "max_price": "100000",
        "min_price": "0.0143", "tick_scheme": None,
    },
)
MINUTE_NS = 60 * 10**9
DAY_1, DAY_2, DAY_3 = date(2025, 8, 28), date(2025, 8, 29), date(2025, 8, 30)


def test_selects_days_the_catalog_or_raw_bars_lack(tmp_path):
    catalog = ParquetDataCatalog(str(tmp_path))
    px, qty = INSTRUMENT.make_price(1), INSTRUMENT.make_qty(1)
    start = day_bounds(DAY_1)[0]
    catalog.write_trades([TradeTick(INSTRUMENT.id, px, qty, AggressorSide.BUY, TradeId("1"), start, start)])
    kind = BarType.from_str(bar_type(INSTRUMENT.id.value))
    last_minute_of_day_2 = day_bounds(DAY_3)[0] - MINUTE_NS
    catalog.write_bars(
        [
            Bar(kind, px, px, px, px, qty, opened, opened + MINUTE_NS)
            for opened in (start, last_minute_of_day_2)
        ],
    )
    raw_root = tmp_path / "raw"
    raw_bar_path(raw_root, "XRPUSDT", DAY_1).parent.mkdir(parents=True)
    raw_bar_path(raw_root, "XRPUSDT", DAY_1).touch()

    tasks = days_to_ingest(catalog, raw_root, {"XRPUSDT": DAY_1}, DAY_1, DAY_3)

    assert set(tasks) == {
        Task("XRPUSDT", TRADES, DAY_2),
        Task("XRPUSDT", TRADES, DAY_3),
        Task("XRPUSDT", BARS, DAY_2),  # in the catalog, but its raw file is missing
        Task("XRPUSDT", BARS, DAY_3),
    }


def test_skips_days_before_the_first_day(tmp_path):
    catalog = ParquetDataCatalog(str(tmp_path))

    tasks = days_to_ingest(catalog, tmp_path / "raw", {"XRPUSDT": DAY_3}, DAY_1, DAY_3)

    assert set(tasks) == {Task("XRPUSDT", TRADES, DAY_3), Task("XRPUSDT", BARS, DAY_3)}


def write_raw_bars(path, day: date, close: float) -> None:
    opens = [day_bounds(day)[0] // 1_000_000 + minute * 60_000 for minute in range(3)]
    rows = "\n".join(f"{opened},1.0,{close},1.0,{close},5.0,{opened + 59_999},5.0,2,1.0,1.0,0" for opened in opens)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{day}.csv", rows + "\n")


def test_rewrites_days_that_share_one_catalog_file(tmp_path):
    catalog = ParquetDataCatalog(str(tmp_path))
    catalog.write_instruments([INSTRUMENT])
    kind = BarType.from_str(bar_type(INSTRUMENT.id.value))
    px, qty = INSTRUMENT.make_price(1), INSTRUMENT.make_qty(1)
    catalog.write_bars(
        [
            Bar(kind, px, px, px, px, qty, opened, opened + MINUTE_NS)
            for day in (DAY_1, DAY_2, DAY_3)
            for opened in (day_bounds(day)[0], day_bounds(day)[0] + 720 * MINUTE_NS)
        ],
    )
    raw_root = tmp_path / "raw"
    for day, close in ((DAY_1, 1.5), (DAY_2, 2.5)):
        write_raw_bars(raw_bar_path(raw_root, "XRPUSDT", day), day, close)

    for day in (DAY_1, DAY_2):
        result = run_day(Task("XRPUSDT", BARS, day), tmp_path, raw_root, None)
        assert result.error is None

    bars = sorted(catalog.query_bars([str(kind)]), key=lambda bar: bar.ts_event)
    closes = [(datetime.fromtimestamp(bar.ts_event // 10**9, tz=UTC).date(), bar.close.as_double()) for bar in bars]
    assert closes == [(DAY_1, 1.5)] * 3 + [(DAY_2, 2.5)] * 3 + [(DAY_3, 1.0)] * 2
    intervals = sorted(catalog.get_intervals(NautilusDataType.Bar, str(kind)))
    assert all(previous[1] < current[0] for previous, current in itertools.pairwise(intervals))


def trades(ids: list[int]) -> pd.DataFrame:
    start = day_bounds(DAY_2)[0]
    return pd.DataFrame(
        {
            "id": ids,
            "price": [1.0 + index / 10_000 for index in range(len(ids))],
            "qty": [1.0] * len(ids),
            "ts_event": [start + index for index in range(len(ids))],
        },
    )


def test_keeps_the_first_trade_of_a_repeated_id():
    kept, dropped = drop_repeated_ids(trades([1, 2, 2, 3]), previous_id=None)

    assert kept["id"].tolist() == [1, 2, 3]
    assert kept["price"].tolist() == [1.0, 1.0001, 1.0003]
    assert dropped == 1


def test_drops_a_repeat_of_the_previous_chunk_last_id():
    kept, dropped = drop_repeated_ids(trades([3, 4]), previous_id=3)

    assert kept["id"].tolist() == [4]
    assert dropped == 1


def test_rejects_an_id_that_goes_back():
    kept, _ = drop_repeated_ids(trades([5, 6, 2, 7]), previous_id=None)

    with pytest.raises(ValueError, match="does not increase"):
        validate_trades(kept, None, None, *day_bounds(DAY_2), price_precision=4, size_precision=1)


def test_keeps_prices_finer_than_the_current_tick_size():
    coarse_tick = CryptoPerpetual.from_dict({**CryptoPerpetual.to_dict(INSTRUMENT), "price_increment": "0.0100"})
    start = day_bounds(DAY_1)[0]
    trade_ticks = to_trade_ticks(
        pd.DataFrame({"id": [1], "price": [22.858], "qty": [1.0], "is_buyer_maker": [True], "ts_event": [start]}),
        coarse_tick,
    )
    bars = to_bars(
        pd.DataFrame(
            {"open": [22.858], "high": [22.861], "low": [22.851], "close": [22.857], "volume": [1.0], "ts_event": [start]},
        ),
        coarse_tick,
    )

    assert str(trade_ticks[0].price) == "22.8580"
    assert [str(price) for price in (bars[0].open, bars[0].high, bars[0].low, bars[0].close)] == [
        "22.8580", "22.8610", "22.8510", "22.8570",
    ]


def test_orders_trades_sharing_a_millisecond_by_ts_init():
    start = day_bounds(DAY_1)[0]
    expected = [start, start + 1, start + 2, start + 1_000_000, start + 1_000_001]

    for dtype in ("int64", "uint64"):
        ts_event = pd.Series([start, start, start, start + 1_000_000, start + 1_000_000], dtype=dtype)
        assert trade_ts_init(ts_event).tolist() == expected
