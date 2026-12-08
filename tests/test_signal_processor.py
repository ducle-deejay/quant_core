import numpy as np
import pandas as pd

from methodica.core.signal_processor import standardize


def test_standardize_keeps_scale_when_a_few_values_are_extreme():
    rng = np.random.default_rng(0)
    signal = pd.Series(rng.normal(size=10_000))
    extreme = np.arange(len(signal)) % 500 == 0
    signal[extreme] = 1e10
    in_fit = np.ones(len(signal), dtype=bool)

    z = standardize(signal, in_fit)

    assert z[~extreme].std() > 0.5


def test_standardize_returns_nan_for_a_constant_signal():
    signal = pd.Series(np.ones(100))

    assert standardize(signal, np.ones(100, dtype=bool)).isna().all()
