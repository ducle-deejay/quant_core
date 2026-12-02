import numpy as np

from methodica.core.dsl import compute
from methodica.core.dsl.rewriter import simplify


def compute_signal(expression, minute_bars):
    with np.errstate(all="ignore"):
        return compute(simplify(expression), minute_bars).replace([np.inf, -np.inf], np.nan)


def standardize(signal, in_fit, clip=3, winsor_quantile=0.01):
    lower, upper = signal[in_fit].quantile([winsor_quantile, 1 - winsor_quantile])
    winsorized = signal.clip(lower, upper)
    mean, std = winsorized[in_fit].mean(), winsorized[in_fit].std()
    if not std > 0:
        return signal * np.nan
    return ((winsorized - mean) / std).clip(-clip, clip)
