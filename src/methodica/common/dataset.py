from importlib.metadata import entry_points


DATA_SOURCE_GROUP = "methodica.data_sources"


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
