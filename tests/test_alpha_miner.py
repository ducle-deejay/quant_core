import ast
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from methodica.alpha_miner.adapter import to_tree
from methodica.alpha_miner.algorithms import evaluate, evolve, hall_of_fame
from methodica.alpha_miner.search_space import build_primitive_set
from methodica.core.dsl import compute
from methodica.core.dsl.validator import validate
from methodica.core.dsl.rewriter import dedup_key, negate
from methodica.core.labeler import forward_return
from methodica.core.metrics import residual_tstat
from methodica.core.signal_processor import compute_signal, orthogonalize


@pytest.fixture
def bars():
    rng = np.random.default_rng(0)
    close = 1_000 + rng.normal(size=500).cumsum()
    spread = rng.uniform(0.1, 1.0, size=500)
    return pd.DataFrame({
        "open": close + rng.normal(scale=0.2, size=500),
        "high": close + spread,
        "low": close - spread,
        "close": close,
        "volume": rng.integers(1, 100, size=500).astype(float),
    }, index=pd.date_range("2021-01-04 02:00", periods=500, freq="min", tz="UTC"))


def abs_ic(bars):
    fwd_ret = forward_return(bars.close, 10)

    def fitness(alpha):
        with np.errstate(all="ignore"):
            value = compute_signal(alpha, bars).corr(fwd_ret)
        return abs(value) if np.isfinite(value) else 0.0

    return fitness


@pytest.fixture
def pset():
    return build_primitive_set(horizon=10)


def test_evolve_is_reproducible_with_same_seed(bars, pset):
    first = evolve(abs_ic(bars), pset, population_size=20, seed=7)
    second = evolve(abs_ic(bars), pset, population_size=20, seed=7)

    assert first == second


def test_evolve_with_constant_seeds_yields_valid_dsl(bars, pset):
    seeds = [
        "(ewma(close, 12) - ewma(close, 26) - ewma(ewma(close, 12) - ewma(close, 26), 9)) / ewm_std(ts_delta(close, 1), 26)",
        "(close - ts_min(low, 40)) / (ts_max(high, 40) - ts_min(low, 40)) - 0.5",
        "-ewma((2 * close - high - low) / (high - low + 0.1), 5)",
    ]
    scores = evolve(abs_ic(bars), pset, seeds=seeds, population_size=20, seed=0)

    for expression in scores:
        compute(expression, bars)


EVOLVE_IN_A_NEW_PROCESS = """
import numpy as np
import pandas as pd
from methodica.alpha_miner.algorithms import evolve
from methodica.alpha_miner.search_space import build_primitive_set
from methodica.core.dsl import compute

rng = np.random.default_rng(0)
close = pd.Series(1_000 + rng.normal(size=2_000).cumsum())
bars = pd.DataFrame({"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": rng.integers(1, 100, size=2_000).astype(float)})
fwd_ret = close.shift(-10) / close - 1

def fitness(alpha):
    with np.errstate(all="ignore"):
        value = compute(alpha, bars).corr(fwd_ret)
    return abs(value)

print(sorted(evolve(fitness, build_primitive_set(horizon=10), population_size=30, generations=3).items()))
"""


def test_evolve_is_reproducible_across_processes():
    outputs = {
        subprocess.run([sys.executable, "-c", EVOLVE_IN_A_NEW_PROCESS], env={**os.environ, "PYTHONHASHSEED": str(hash_seed)}, capture_output=True, text=True, check=True).stdout
        for hash_seed in range(4)
    }
    assert len(outputs) == 1


def test_evolve_scores_each_alpha_once(bars, pset):
    scores = evolve(abs_ic(bars), pset, population_size=20, generations=10, seed=1)

    keys = [dedup_key(expression) for expression in scores]
    assert len(keys) == len(set(keys))


def test_evaluate_scores_undefined_fitness_as_zero_and_counts_it(pset):
    trees = [to_tree(expression, pset) for expression in ("close", "volume")]
    scores = {}

    new_alphas, fitness_undefined = evaluate(trees, scores, lambda alpha: float("nan") if alpha == "volume" else 1.0)

    assert scores == {"close": 1.0, "volume": 0.0}
    assert (new_alphas, fitness_undefined) == (2, 1)


def test_evolve_scores_only_valid_alphas(bars, pset):
    scored = []

    def fitness(alpha):
        scored.append(alpha)
        return abs_ic(bars)(alpha)

    evolve(fitness, pset, population_size=20, generations=3, seed=1)

    assert scored
    for alpha in scored:
        validate(alpha)


def test_evolve_keeps_the_best_alpha_seen_even_if_it_leaves_the_population(pset):
    best = "ts_delta(close, 5) / ts_std(close, 20)"

    scores = evolve(lambda alpha: float(alpha == best), pset, seeds=[best], population_size=20, generations=5, elite_size=0, seed=0)

    assert max(scores, key=scores.get) == best


def test_hall_of_fame_keeps_one_alpha_per_group_and_rejects_rare_signals():
    rng = np.random.default_rng(0)
    periods = 5_000
    market = pd.Series(rng.normal(size=periods))
    strong = market + rng.normal(size=periods)
    signals = {
        "strong": strong,
        "strong_copy": strong * 1.01,
        "rare": pd.Series(np.where(np.arange(periods) < 50, rng.normal(size=periods), np.nan)),
    }
    for name in range(30):
        signals[f"noise_{name}"] = pd.Series(rng.normal(size=periods))

    def residual_returns(name):
        return (signals[name] * market * 0.01).fillna(0.0)

    scores = {"strong": 3.0, "strong_copy": 2.9, "rare": 2.8, **{f"noise_{name}": 1.0 for name in range(30)}}
    accepted = hall_of_fame(scores, signals.__getitem__, 0.7, residual_returns)

    assert accepted.expression.tolist() == ["strong"]


def test_hall_of_fame_accepts_no_alpha_from_pure_noise():
    for seed in range(10):
        rng = np.random.default_rng(seed)
        market = pd.Series(rng.normal(size=2_000))
        signals = {f"noise_{name}": pd.Series(rng.normal(size=2_000)) for name in range(300)}

        def residual_returns(name):
            return (signals[name] * market).fillna(0.0)

        accepted = hall_of_fame({name: 1.0 for name in signals}, signals.__getitem__, 0.7, residual_returns)

        assert accepted.empty, seed


def test_residual_is_exactly_zero_only_for_signals_the_pool_spans():
    rng = np.random.default_rng(0)
    periods = 5_000
    pool = pd.DataFrame({"a": rng.normal(size=periods), "b": rng.normal(size=periods)})
    fwd_ret = pool.a * 0.01 + pd.Series(rng.normal(size=periods))

    for signal in (pool.a, 2 * pool.a - pool.b + 0.5):
        assert (orthogonalize(signal, pool) == 0.0).all()
        assert residual_tstat(signal, fwd_ret, 1, pool) == 0.0

    novel = pool.a + 1e-5 * pd.Series(rng.normal(size=periods))
    assert orthogonalize(novel, pool).std() > 0


@pytest.mark.parametrize(
    ("expression", "equivalent"),
    [
        ("--close", "close"),
        ("-ts_mean(close, 5)", "ts_mean(close, 5)"),
        ("-(-ts_mean(-(-close), 5))", "ts_mean(close, 5)"),
        ("ewma(---close, 5)", "ewma(-close, 5)"),
        ("-open / ts_std(close, 40)", "open / ts_std(close, 40)"),
        ("ewma(open / -volume, 5)", "ewma(-(open / volume), 5)"),
        ("volume * close", "close * volume"),
        ("(high * low) * close", "close * (low * high)"),
        ("ewma((-high) * low * close, 5)", "ewma(-(close * high * low), 5)"),
        ("(high + low) + (close + open)", "open + (close + (low + high))"),
        ("close - volume", "volume - close"),
        ("close - -volume", "close + volume"),
        ("-close - volume", "close + volume"),
        ("0.5 - -(close / volume)", "close / volume + 0.5"),
        ("(ewma(open, 100) - low) / ts_std(close, 20)", "(low - ewma(open, 100)) / ts_std(close, 20)"),
        ("2 * close + 1", "close"),
        ("ts_mean(ts_delta(close, 5), 10)", "ts_delta(ts_mean(close, 10), 5)"),
    ],
)
def test_dedup_key_merges_algebraically_equal_expressions(expression, equivalent):
    assert dedup_key(expression) == dedup_key(equivalent)


@pytest.mark.parametrize(
    ("expression", "different"),
    [
        ("close / volume", "volume / close"),
        ("(close - volume) + high", "(volume - close) + high"),
        ("ewma(close, 5) + volume", "ewma(close + volume, 5)"),
    ],
)
def test_dedup_key_keeps_different_expressions_apart(expression, different):
    assert dedup_key(expression) != dedup_key(different)


@pytest.mark.parametrize(
    ("expression", "negated"),
    [
        ("close - open", "open - close"),
        (
            "(ewma(close, 100) - ewma(close, 50)) / ts_max(volume, 20)",
            "(ewma(close, 50) - ewma(close, 100)) / ts_max(volume, 20)",
        ),
        ("close / ts_std(close, 20)", "-close / ts_std(close, 20)"),
        ("-close * volume", "close * volume"),
        ("ewma(close, 5)", "-ewma(close, 5)"),
        ("close + volume", "-(close + volume)"),
    ],
)
def test_negate_pushes_the_sign_inside(expression, negated):
    assert ast.unparse(negate(ast.parse(expression, mode="eval"))) == negated

