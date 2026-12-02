import inspect

import numpy as np
import pandas as pd
import pytest

from methodica.core.dsl import compute
from methodica.core.dsl.operators import OPERATORS
from methodica.core.dsl.rewriter import LINEAR_FILTERS, ORDER_OPERATORS, SCALE_OPERATORS, depth, simplify
from methodica.core.dsl.validator import validate
from methodica.core.dsl.types import OPERATOR_TYPES


@pytest.fixture
def bars():
    rng = np.random.default_rng(0)
    close = 1_000 + rng.normal(size=500).cumsum()
    return pd.DataFrame({"close": close, "volume": rng.integers(1, 100, size=500)})


def ema_cross(bars):
    close = bars.close
    fast = close.ewm(span=10, adjust=False, min_periods=10).mean()
    slow = close.ewm(span=20, adjust=False, min_periods=20).mean()
    price_std = close.diff().ewm(span=20, adjust=False, min_periods=20).std()
    return (fast - slow) / price_std


def test_expression_matches_hand_written_alpha(bars):
    result = compute("(ewma(close, 10) - ewma(close, 20)) / ewm_std(ts_delta(close, 1), 20)", bars)

    pd.testing.assert_series_equal(result, ema_cross(bars), check_exact=True)


@pytest.mark.parametrize(
    "expression",
    [
        "open",
        "unknown_op(close, 3)",
        "close.__class__",
        "ewma(close, span=10)",
        "close > 1",
        "close[0]",
        "'close'",
        "__import__('os')",
    ],
)
def test_rejects_expression_outside_whitelist(bars, expression):
    with pytest.raises(ValueError):
        compute(expression, bars)


def test_every_operator_declares_one_type_per_parameter():
    for name, operator in OPERATORS.items():
        argument_types, _ = OPERATOR_TYPES[name]
        assert len(inspect.signature(operator).parameters) == len(argument_types), name


@pytest.mark.parametrize(
    "expression",
    [
        pytest.param("ts_max(volume, 160) / ts_max(volume, 160)", id="inverse"),
        pytest.param("(high + low) - (low + high)", id="commutativity"),
        pytest.param("close * (high + low) - (close * high + close * low)", id="distributivity"),
        pytest.param("(close * volume) / volume - close", id="cancellation"),
        pytest.param("abs(close) - abs(-close)", id="abs-sign"),
        pytest.param("abs(abs(close)) - abs(close)", id="abs-idempotence"),
        pytest.param("abs(close) * abs(close) - close * close", id="abs-square"),
        pytest.param("ts_mean(close + volume, 10) - ts_mean(close, 10) - ts_mean(volume, 10)", id="filter-linearity"),
        pytest.param("ts_mean(ts_delta(close, 5), 10) - ts_delta(ts_mean(close, 10), 5)", id="filter-commutation"),
        pytest.param("ts_std(close + high / high, 20) - ts_std(close, 20)", id="translation-and-sign-invariance"),
        pytest.param("ts_max(close, 20) + ts_min(-close, 20)", id="order-symmetry"),
        pytest.param("ts_corr(ts_max(volume, 160), ts_max(volume, 160), 40)", id="correlation-identity"),
        pytest.param("ts_corr(close, -close, 10)", id="correlation-sign"),
        pytest.param("ts_corr(close + close, close, 10)", id="correlation-affine-invariance"),
        pytest.param("close / (open - open)", id="undefined-division"),
    ],
)
def test_validate_rejects_expressions_equal_to_a_constant_or_undefined(expression):
    with pytest.raises(ValueError):
        validate(expression)


@pytest.mark.parametrize(
    "expression",
    [
        "close + close",
        "close * close",
        "close - -close",
        "abs(close) - close",
        "ts_std(close, 20) + ts_std(-close, 20)",
        "ts_max(close + volume, 10) - ts_max(close, 10) - ts_max(volume, 10)",
        "ts_mean(close * volume, 10) - ts_mean(close, 10) * ts_mean(volume, 10)",
        "ts_corr(close, ts_mean(close, 5), 10)",
        "ts_max(ts_corr(low, low, 20), 10) - open",
    ],
)
def test_validate_accepts_expressions_that_depend_on_data(expression):
    validate(expression)


def test_declared_algebraic_properties_hold_for_operators():
    rng = np.random.default_rng(0)
    x = pd.Series(100 + rng.normal(size=500).cumsum())
    y = pd.Series(50 + rng.normal(size=500).cumsum())

    def close_to(left, right):
        both = pd.concat([left, right], axis=1).dropna()
        return np.allclose(both.iloc[:, 0], both.iloc[:, 1])

    for name in LINEAR_FILTERS:
        assert close_to(OPERATORS[name](2 * x - y, 10), 2 * OPERATORS[name](x, 10) - OPERATORS[name](y, 10)), name
    for name in SCALE_OPERATORS:
        assert close_to(OPERATORS[name](-x + 7, 10), OPERATORS[name](x, 10)), name
    for name, mirror in ORDER_OPERATORS.items():
        assert close_to(OPERATORS[name](-x, 10), -OPERATORS[mirror](x, 10)), name


def test_division_and_correlation_stay_defined_where_the_denominator_is_zero():
    flat = pd.Series([5.0] * 30 + list(range(30)))
    data = pd.DataFrame({"close": flat, "volume": flat.diff().fillna(0.0)})

    ratio = compute("close / volume", data)
    correlation = compute("ts_corr(close, volume, 10)", data)

    assert np.isfinite(ratio).all()
    assert correlation.iloc[:9].isna().all()
    assert correlation.iloc[9:].notna().all()
    assert (correlation.iloc[9:29] == 0).all()
    assert np.allclose(compute("ts_corr(close, close, 10)", data).iloc[39:], 1.0)


EQUIVALENT_WRITINGS = [
    ("open + (close + ts_min(close, 40))", "close + open + ts_min(close, 40)"),
    ("ts_mean(open - close * open, 40)", "ts_mean(open, 40) - ts_mean(close * open, 40)"),
    ("ts_min(low * (close + close), 20)", "2 * ts_min(close * low, 20)"),
    ("ts_mean(low, 10) / ts_max(high, 320) - abs(ts_delta(high, 160))", "(ts_mean(low, 10) - abs(ts_delta(high, 160)) * ts_max(high, 320)) / ts_max(high, 320)"),
]
SIGNED_ALPHAS = [
    "-ts_delta(close, 3) / ewm_std(ts_delta(close, 1), 20)",
    "-(close - ts_mean(close, 30)) / ts_std(close, 30)",
    "(ewma(close, 5) - ewma(close, 10) - ewma(ewma(close, 5) - ewma(close, 10), 8)) / ewm_std(ts_delta(close, 3), 10)",
    "ts_delta(close, 5) / ewm_std(ts_delta(close, 2), 10) * ts_mean(volume, 5) / ts_mean(volume, 30)",
    "ts_corr(ts_delta(close, 3), ts_mean(volume, 3), 60) - ts_max(-close, 10)",
]


@pytest.mark.parametrize(("expression", "equivalent"), EQUIVALENT_WRITINGS)
def test_equivalent_writings_simplify_to_one_form_with_one_depth(expression, equivalent):
    assert simplify(expression) == simplify(equivalent)
    assert depth(expression) == depth(equivalent)


@pytest.mark.parametrize("expression", [*SIGNED_ALPHAS, *(pair[0] for pair in EQUIVALENT_WRITINGS)])
def test_simplify_is_stable(expression):
    assert simplify(simplify(expression)) == simplify(expression)


@pytest.mark.parametrize("expression", SIGNED_ALPHAS)
def test_simplified_form_computes_the_same_signal_with_the_same_sign(bars, expression):
    warmed_up = slice(200, None)
    original = compute(expression, bars).iloc[warmed_up]
    simplified = compute(simplify(expression), bars).iloc[warmed_up]
    assert np.allclose(original, simplified, rtol=1e-9, atol=1e-12)
