import ast

import numpy as np
import pandas as pd

from methodica.alpha_miner.algorithms import evolve, hall_of_fame
from methodica.alpha_miner.fitness import compile_fitness
from methodica.alpha_miner.search_space import build_primitive_set
from methodica.common.dataset import load_bars, session_bars
from methodica.core.dsl.rewriter import negate
from methodica.core.dsl.validator import validate
from methodica.core.labeler import fit_target
from methodica.core.metrics import ic
from methodica.core.signal_processor import compute_signal, orthogonalize, standardize


def orient(alpha, fit_signal, fwd_ret):
    with np.errstate(all="ignore"):
        value = ic(fit_signal(alpha), fwd_ret)
    if not np.isfinite(value) or value >= 0:
        return alpha
    return ast.unparse(negate(ast.parse(alpha, mode="eval")))


def _is_valid(expression):
    try:
        validate(expression)
    except (ValueError, TypeError):
        return False
    return True


def run_alpha_miner(*, instrument_id, seeds=(), fitness="abs(residual_tstat)", horizon=10, population_size=100, max_depth=3, seed=0, tournament_size=3, elite_size=2, generations=20, niche_radius=0.3):
    bars = session_bars(load_bars(instrument_id), "1-MINUTE")
    in_fit, fwd_ret = fit_target(bars, horizon)
    periods = fwd_ret.index[::horizon]
    niche_signals = {}

    def fit_signal(expression):
        with np.errstate(all="ignore"):
            signal = standardize(compute_signal(expression, bars), in_fit)[in_fit]
        niche_signals[expression] = signal.iloc[::horizon]
        return signal

    pool = pd.DataFrame({expression: fit_signal(expression) for expression in seeds if _is_valid(expression)})

    def strategy_returns(expression):
        signal = fit_signal(expression)
        with np.errstate(all="ignore"):
            information = orthogonalize(signal, pool) if not pool.empty else signal.dropna()
        returns = (information * fwd_ret.reindex(information.index)).reindex(periods).fillna(0.0)
        return returns * (np.sign(returns.mean()) or 1.0)

    objective = compile_fitness(fitness, fit_signal, fwd_ret, horizon, pool)
    pset = build_primitive_set(horizon)

    scores = evolve(objective, pset, seeds, population_size, max_depth, seed, tournament_size, elite_size, generations, niche_signals.__getitem__, niche_radius)
    accepted = hall_of_fame(scores, niche_signals.__getitem__, niche_radius, strategy_returns)
    accepted["expression"] = [orient(alpha, fit_signal, fwd_ret) for alpha in accepted.expression]
    return accepted
