import numpy as np

from methodica.core.dsl import compute
from methodica.core.dsl.rewriter import simplify


def compute_signal(expression, minute_bars):
    with np.errstate(all="ignore"):
        return compute(simplify(expression), minute_bars).replace([np.inf, -np.inf], np.nan)


def standardize(signal, in_fit, clip=3):
    mean, std = signal[in_fit].mean(), signal[in_fit].std()
    return ((signal - mean) / std).clip(-clip, clip)
