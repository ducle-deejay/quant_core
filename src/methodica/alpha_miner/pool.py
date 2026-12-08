import logging
from statistics import NormalDist

import numpy as np
import pandas as pd

from methodica.alpha_miner.algorithms import evolve
from methodica.core.dsl.validator import validate
from methodica.core.metrics import ic_tstat, residual_ic_tstat
from methodica.core.signal_processor import compute_signal, standardize

logger = logging.getLogger(__name__)

FAMILY_WISE_ERROR_RATE = 0.05


def fit_signal(alpha, bars, in_fit):
    with np.errstate(all="ignore"):
        return standardize(compute_signal(alpha, bars), in_fit)[in_fit]


def seed_pool(seeds, bars, in_fit):
    valid = []
    for alpha in seeds:
        try:
            validate(alpha)
            valid.append(alpha)
        except (ValueError, TypeError) as error:
            logger.warning('seed_rejected alpha="%s" reason="%s"', alpha, error)
    pool = pd.DataFrame({alpha: fit_signal(alpha, bars, in_fit) for alpha in valid})
    logger.info("pool_built seeds=%d/%d", len(valid), len(seeds))
    return pool


def bonferroni_threshold(alphas_tested):
    return NormalDist().inv_cdf(1 - FAMILY_WISE_ERROR_RATE / 2 / max(alphas_tested, 1))


def cluster_member(signal, pool, horizon, max_correlation):
    if pool.empty:
        return None
    correlations = pool.iloc[::horizon].corrwith(signal.iloc[::horizon]).abs()
    return correlations.idxmax() if correlations.max() >= max_correlation else None


def candidates(new_test_statistics, candidate_signals, threshold):
    ranked = sorted(new_test_statistics.items(), key=lambda item: abs(item[1]), reverse=True)
    return {alpha: candidate_signals[alpha] for alpha, test_statistic in ranked if abs(test_statistic) > threshold}


def update_pool(pool, candidates, fwd_ret, horizon, threshold, max_correlation):
    for alpha, signal in candidates.items():
        member = cluster_member(signal, pool, horizon, max_correlation)
        if member is None:
            if abs(residual_ic_tstat(signal, fwd_ret, horizon, pool)) > threshold:
                pool = pool.assign(**{alpha: signal})
        else:
            rest = pool.drop(columns=member)
            if abs(residual_ic_tstat(signal, fwd_ret, horizon, rest)) > abs(residual_ic_tstat(pool[member], fwd_ret, horizon, rest)):
                pool = rest.assign(**{alpha: signal})
    return pool


def evolve_run(run, run_data):
    search_mode, random_seed = run
    bars, in_fit, fwd_ret, horizon, pool = (run_data[name] for name in ("bars", "in_fit", "fwd_ret", "horizon", "pool"))
    test_statistics, candidate_signals = {}, {}

    def fitness(alpha):
        signal = fit_signal(alpha, bars, in_fit)
        test_statistic = ic_tstat(signal, fwd_ret, horizon)
        test_statistics[alpha] = test_statistic if np.isfinite(test_statistic) else 0.0
        if abs(test_statistics[alpha]) > bonferroni_threshold(len(test_statistics)):
            candidate_signals[alpha] = signal
        member = cluster_member(signal, pool, horizon, run_data["max_correlation"]) if search_mode == "exploit" else None
        return abs(residual_ic_tstat(signal, fwd_ret, horizon, pool.drop(columns=member) if member else pool))

    seeds = list(pool.columns) if search_mode == "exploit" else []
    evolve(fitness, run_data["pset"], seeds, run_data["population_size"], run_data["max_depth"], random_seed, run_data["tournament_size"], run_data["elite_size"], run_data["generations"])
    return test_statistics, candidate_signals
