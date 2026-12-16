import numpy as np

from methodica.core.dsl import compute
from methodica.core.dsl.rewriter import simplify


RESIDUAL_TOLERANCE = 1e-8


def compute_signal(expression, minute_bars):
    with np.errstate(all="ignore"):
        return compute(simplify(expression), minute_bars).replace([np.inf, -np.inf], np.nan)


def standardization_params(signal, in_fit, clip=3, winsor_quantile=0.01):
    lower, upper = signal[in_fit].quantile([winsor_quantile, 1 - winsor_quantile])
    winsorized = signal[in_fit].clip(lower, upper)
    return lower, upper, winsorized.mean(), winsorized.std(), clip


def apply_standardization(signal, params):
    lower, upper, mean, std, clip = params
    if not std > 0:
        return signal * np.nan
    return ((signal.clip(lower, upper) - mean) / std).clip(-clip, clip)


def standardize(signal, in_fit, clip=3, winsor_quantile=0.01):
    return apply_standardization(
        signal, standardization_params(signal, in_fit, clip, winsor_quantile)
    )


def orthogonalize(signal, pool):
    rows = signal.notna() & pool.notna().all(axis=1)
    X = np.column_stack([np.ones(rows.sum()), pool[rows]])
    beta = np.linalg.lstsq(X, signal[rows], rcond=None)[0]
    residual = signal[rows] - X @ beta
    if not residual.std() / signal[rows].std() > RESIDUAL_TOLERANCE:
        return residual * 0.0
    return residual
