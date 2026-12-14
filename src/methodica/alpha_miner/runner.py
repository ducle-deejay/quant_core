import logging
import os
from datetime import datetime
from pathlib import Path

from methodica.alpha_miner.executor import batch_results
from methodica.alpha_miner.executor import run_batch
from methodica.alpha_miner.executor import search_runs
from methodica.alpha_miner.pool import bonferroni_threshold
from methodica.alpha_miner.pool import candidates
from methodica.alpha_miner.pool import seed_pool
from methodica.alpha_miner.pool import update_pool
from methodica.alpha_miner.screener import accepted_clusters
from methodica.alpha_miner.screener import cluster_performance
from methodica.alpha_miner.screener import sampled_signals
from methodica.alpha_miner.search_space import build_primitive_set
from methodica.common.dataset import load_bars
from methodica.common.dataset import load_market
from methodica.common.logs import log_to
from methodica.common.resampling import session_bars
from methodica.common.run_record import run_config
from methodica.common.run_record import save_json
from methodica.core.labeler import fit_target


logger = logging.getLogger(__name__)


def load_fit_data(instrument_id, horizon):
    bars = session_bars(load_bars(instrument_id), "1-MINUTE", load_market(instrument_id).sessions)
    in_fit, fwd_ret = fit_target(bars, horizon)
    logger.info(
        "data_loaded sample=fit instrument=%s start=%s end=%s bars=%d horizon_bars=%d",
        instrument_id,
        fwd_ret.index[0].date(),
        fwd_ret.index[-1].date(),
        len(fwd_ret),
        horizon,
    )
    return bars, in_fit, fwd_ret


def mine(pool, run_data, pairs, random_seed):
    horizon, fwd_ret, max_correlation = (
        run_data["horizon"],
        run_data["fwd_ret"],
        run_data["max_correlation"],
    )
    runs = search_runs(pairs, random_seed)
    workers = min(os.cpu_count() or 1, 2 * pairs)
    logger.info(
        "mining_started pairs=%d population_size=%d generations=%d elite_size=%d tournament_size=%d max_depth=%d max_correlation=%.2f random_seed=%d workers=%d",
        pairs,
        run_data["population_size"],
        run_data["generations"],
        run_data["elite_size"],
        run_data["tournament_size"],
        run_data["max_depth"],
        max_correlation,
        random_seed,
        workers,
    )
    test_statistics, kept_signals = {}, sampled_signals(pool, horizon)
    for start in range(0, len(runs), workers):
        batch = runs[start : start + workers]
        new_test_statistics, candidate_signals = batch_results(
            run_batch(batch, {**run_data, "pool": pool}, len(batch)), test_statistics
        )
        test_statistics |= new_test_statistics
        threshold = bonferroni_threshold(len(test_statistics))
        batch_candidates = candidates(new_test_statistics, candidate_signals, threshold)
        kept_signals |= sampled_signals(batch_candidates, horizon)
        pool = update_pool(pool, batch_candidates, fwd_ret, horizon, threshold, max_correlation)
        logger.info(
            "batch_done runs=%d/%d alphas_tested=%d bonferroni_threshold=%.2f candidates=%d pool_size=%d",
            start + len(batch),
            len(runs),
            len(test_statistics),
            threshold,
            len(batch_candidates),
            pool.shape[1],
        )
    return test_statistics, kept_signals


def run_alpha_miner(
    *,
    instrument_id,
    horizon=10,
    seeds=(),
    max_correlation=0.7,
    pairs=8,
    random_seed=0,
    population_size=25,
    generations=20,
    max_depth=3,
    tournament_size=3,
    elite_size=2,
    log_level="INFO",
    output_dir=None,
    **market_params,
):
    parameters = {
        name: value
        for name, value in locals().items()
        if name not in ("log_level", "output_dir", "market_params")
    } | market_params
    run_id = f"{datetime.now():%Y%m%dT%H%M%S}"
    run_dir = None if output_dir is None else Path(output_dir) / run_id
    with log_to(log_level, None if run_dir is None else run_dir / "miner.log"):
        bars, in_fit, fwd_ret = load_fit_data(instrument_id, horizon)
        save_json(run_dir, "config.json", run_config(run_id, fwd_ret, parameters))
        pool = seed_pool(seeds, bars, in_fit)
        run_data = dict(
            bars=bars,
            in_fit=in_fit,
            fwd_ret=fwd_ret,
            horizon=horizon,
            max_correlation=max_correlation,
            pset=build_primitive_set(horizon, load_market(instrument_id).sessions),
            population_size=population_size,
            generations=generations,
            max_depth=max_depth,
            tournament_size=tournament_size,
            elite_size=elite_size,
        )
        test_statistics, kept_signals = mine(pool, run_data, pairs, random_seed)
        clusters = accepted_clusters(test_statistics, kept_signals, max_correlation)
        result = cluster_performance(
            clusters, bars, in_fit, fwd_ret, horizon, instrument_id, market_params
        )
        save_json(run_dir, "result.json", result)
        logger.info("mining_finished accepted=%d output=%s", len(result), run_dir)
        return result
