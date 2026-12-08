from __future__ import annotations

import os
from pathlib import Path

from dotenv import find_dotenv
from dotenv import load_dotenv


CATALOG_DIRS = {
    "HNX": "catalog",
    "BINANCE": "catalog_crypto",
}


def catalog_path(venue: str = "HNX") -> Path:
    load_dotenv(find_dotenv(usecwd=True))
    data_root = os.environ.get("DATA_ROOT")
    if not data_root:
        raise ValueError("DATA_ROOT is not set")
    if venue not in CATALOG_DIRS:
        raise ValueError(f"No catalog for venue {venue}")
    return Path(data_root) / CATALOG_DIRS[venue]
