from __future__ import annotations

import os
from datetime import datetime
from typing import Any

import pandas as pd
from ssi_sdk import Auth
from ssi_sdk.constant import EP_DATA_OHLC

from market_data import LOCAL_TIMEZONE


TIME_FORMAT = "%Y/%m/%d %H:%M:%S"


def request_bars(symbol: str, start: int, end: int) -> Any:
    with Auth(api_key=os.environ["SSI_API_KEY"], api_secret=os.environ["SSI_API_SECRET"]) as auth:
        auth.authenticate()
        response = auth.rest_client.get(
            EP_DATA_OHLC,
            params={
                "symbol": symbol,
                "from": datetime.fromtimestamp(start, LOCAL_TIMEZONE).strftime(TIME_FORMAT),
                "to": datetime.fromtimestamp(end, LOCAL_TIMEZONE).strftime(TIME_FORMAT),
                "timeFrame": "1m",
                "pageIndex": 1,
                "pageSize": 1000,
            },
        )
    return response.get("data") or []


def bars_frame(payload: Any) -> pd.DataFrame:
    rows = payload or []
    return pd.DataFrame(
        {
            "timestamp": pd.to_datetime([row["tradingDate"] for row in rows], format=TIME_FORMAT)
            .tz_localize(LOCAL_TIMEZONE)
            .tz_convert("UTC"),
            "open": [float(row["open"]) for row in rows],
            "high": [float(row["high"]) for row in rows],
            "low": [float(row["low"]) for row in rows],
            "close": [float(row["close"]) for row in rows],
            "volume": [int(row["volume"]) for row in rows],
        },
    )
