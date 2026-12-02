import ast
import logging
import time

import numpy as np
import pandas as pd

from methodica.alpha_miner.algorithms import evolve, hall_of_fame
from methodica.alpha_miner.fitness import compile_fitness
from methodica.alpha_miner.search_space import build_primitive_set
from methodica.common.dataset import load_bars, session_bars
from methodica.common.logs import log_to
from methodica.core.dsl.rewriter import negate
from methodica.core.dsl.validator import validate
from methodica.core.labeler import fit_target
from methodica.core.metrics import ic
from methodica.core.signal_processor import compute_signal, orthogonalize, standardize

logger = logging.getLogger(__name__)


def orient(alpha, fit_signal, fwd_ret):
    with np.errstate(all="ignore"):
        value = ic(fit_signal(alpha), fwd_ret)
    if not np.isfinite(value) or value >= 0:
        return alpha
    return ast.unparse(negate(ast.parse(alpha, mode="eval")))


def _rejection_reason(expression):
    try:
        validate(expression)
    except (ValueError, TypeError) as error:
        return str(error)
    return None


def run_alpha_miner(*, instrument_id, seeds=(), fitness="abs(residual_tstat)", horizon=10, population_size=100, max_depth=3, seed=0, tournament_size=3, elite_size=2, generations=20, max_correlation=0.7, log_level="INFO", log_path=None):
    with log_to(log_level, log_path):
        started = time.monotonic()
        bars = session_bars(load_bars(instrument_id), "1-MINUTE")
        in_fit, fwd_ret = fit_target(bars, horizon)
        periods = fwd_ret.index[::horizon]
        logger.info(
            'run_started instrument=%s fit_start=%s fit_end=%s fit_bars=%d horizon_bars=%d population=%d generations=%d elite=%d tournament=%d max_depth=%d max_correlation=%.2f fitness="%s" seed=%d',
            instrument_id, fwd_ret.index[0].date(), fwd_ret.index[-1].date(), len(fwd_ret), horizon, population_size, generations, elite_size, tournament_size, max_depth, max_correlation, fitness, seed,
        )
        sampled_signals = {}

        def fit_signal(expression):
            with np.errstate(all="ignore"):
                signal = standardize(compute_signal(expression, bars), in_fit)[in_fit]
            sampled_signals[expression] = signal.iloc[::horizon]
            return signal

        valid_seeds = []
        for expression in seeds:
            reason = _rejection_reason(expression)
            if reason is None:
                valid_seeds.append(expression)
            else:
                logger.warning('seed_rejected expression="%s" reason="%s"', expression, reason)
        pool = pd.DataFrame({expression: fit_signal(expression) for expression in valid_seeds})
        logger.info("pool_built seeds=%d/%d elapsed_s=%.1f", len(valid_seeds), len(seeds), time.monotonic() - started)

        def residual_returns(expression):
            signal = fit_signal(expression)
            with np.errstate(all="ignore"):
                information = orthogonalize(signal, pool) if not pool.empty else signal.dropna()
            return (information * fwd_ret.reindex(information.index)).reindex(periods).fillna(0.0)

        objective = compile_fitness(fitness, fit_signal, fwd_ret, horizon, pool)
        pset = build_primitive_set(horizon)

        scores = evolve(objective, pset, valid_seeds, population_size, max_depth, seed, tournament_size, elite_size, generations, sampled_signals.__getitem__, max_correlation)
        accepted = hall_of_fame(scores, sampled_signals.__getitem__, max_correlation, residual_returns)
        accepted["expression"] = [orient(alpha, fit_signal, fwd_ret) for alpha in accepted.expression]
        logger.info("run_finished accepted=%d elapsed_s=%.1f", len(accepted), time.monotonic() - started)
        return accepted
