from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass
from datetime import UTC
from datetime import date
from datetime import datetime
from datetime import timedelta
from pathlib import Path

import requests
from nautilus_trader.adapters.binance import BinanceDataClientConfig
from nautilus_trader.adapters.binance import BinanceInstrumentProviderConfig
from nautilus_trader.adapters.binance import BinanceProductType
from nautilus_trader.adapters.binance.instruments import load_binance_instruments
from nautilus_trader.model import CryptoPerpetual


ARCHIVE_URL = "https://data.binance.vision/data/futures/um/daily"
API_URL = "https://fapi.binance.com/fapi/v1"
TRADES = "trades"
BARS = "bars"
NOT_FOUND = 404
DOWNLOAD_ATTEMPTS = 3
CHUNK_BYTES = 8 * 1024 * 1024
KLINE_LIMIT = 1_500


@dataclass(frozen=True)
class DailyBar:
    trades: int
    volume: str


def instrument_id(symbol: str) -> str:
    return f"{symbol}-PERP.BINANCE"


def archive_url(dataset: str, symbol: str, day: date) -> str:
    if dataset == BARS:
        return f"{ARCHIVE_URL}/klines/{symbol}/1m/{symbol}-1m-{day.isoformat()}.zip"
    return f"{ARCHIVE_URL}/trades/{symbol}/{symbol}-trades-{day.isoformat()}.zip"


def download(url: str, path: Path) -> Path | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.part")
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            checksum = requests.get(f"{url}.CHECKSUM", timeout=60)
            if checksum.status_code == NOT_FOUND:
                return None
            checksum.raise_for_status()
            digest = hashlib.sha256()
            with requests.get(url, stream=True, timeout=60) as response, partial.open("wb") as out:
                response.raise_for_status()
                for chunk in response.iter_content(CHUNK_BYTES):
                    out.write(chunk)
                    digest.update(chunk)
            if digest.hexdigest() != checksum.text.split()[0]:
                raise ValueError(f"SHA-256 mismatch for {url}")
            partial.replace(path)
            return path
        except (requests.RequestException, ValueError):
            partial.unlink(missing_ok=True)
            if attempt == DOWNLOAD_ATTEMPTS:
                raise
            time.sleep(2**attempt)
    return None


def listing_days(symbols: list[str]) -> dict[str, date]:
    response = requests.get(f"{API_URL}/exchangeInfo", timeout=30)
    response.raise_for_status()
    listed = {item["symbol"]: item for item in response.json()["symbols"]}
    missing = [symbol for symbol in symbols if symbol not in listed]
    if missing:
        raise ValueError(f"Not listed on Binance USD-M futures: {missing}")
    return {symbol: datetime.fromtimestamp(listed[symbol]["onboardDate"] / 1000, UTC).date() for symbol in symbols}


def daily_bars(symbol: str, start: date, end: date) -> dict[date, DailyBar]:
    bars: dict[date, DailyBar] = {}
    cursor = _epoch_millis(start)
    stop = _epoch_millis(end + timedelta(days=1))
    while cursor < stop:
        response = requests.get(
            f"{API_URL}/klines",
            params={"symbol": symbol, "interval": "1d", "startTime": cursor, "endTime": stop - 1, "limit": KLINE_LIMIT},
            timeout=30,
        )
        response.raise_for_status()
        rows = response.json()
        if not rows:
            break
        for row in rows:
            bars[datetime.fromtimestamp(row[0] / 1000, UTC).date()] = DailyBar(trades=int(row[8]), volume=row[5])
        cursor = rows[-1][0] + 86_400_000
    return bars


def perpetuals(symbols: list[str]) -> list[CryptoPerpetual]:
    config = BinanceDataClientConfig(
        product_type=BinanceProductType.USD_M,
        instrument_provider=BinanceInstrumentProviderConfig(
            load_all=False,
            load_ids=[instrument_id(symbol) for symbol in symbols],
            log_warnings=False,
        ),
    )
    loaded = {
        instrument.id.value: instrument
        for instrument in asyncio.run(load_binance_instruments(config))
        if isinstance(instrument, CryptoPerpetual)
    }
    missing = [symbol for symbol in symbols if instrument_id(symbol) not in loaded]
    if missing:
        raise ValueError(f"Nautilus did not load Binance perpetuals for {missing}")
    return [loaded[instrument_id(symbol)] for symbol in symbols]


def _epoch_millis(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()) * 1000
