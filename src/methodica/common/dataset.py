from importlib.metadata import entry_points

from methodica.instruments.binance_usdm import BINANCE_USDM_MARKET
from methodica.instruments.vn30f1m import VN30F1M_MARKET


DATA_SOURCE_GROUP = "methodica.data_sources"
MARKETS = {"HNX": VN30F1M_MARKET, "BINANCE": BINANCE_USDM_MARKET}


def data_source():
    sources = list(entry_points(group=DATA_SOURCE_GROUP))
    if len(sources) != 1:
        names = [source.name for source in sources]
        raise RuntimeError(f"Expected one {DATA_SOURCE_GROUP} entry point, found {names}")
    return sources[0].load()


def load_instrument(instrument_id):
    return data_source().load_instrument(instrument_id)


def load_bars(instrument_id):
    return data_source().load_bars(instrument_id)


def load_market(instrument_id):
    venue = instrument_id.rsplit(".", 1)[-1]
    if venue not in MARKETS:
        raise ValueError(f"No market definition for venue {venue}")
    return MARKETS[venue]
