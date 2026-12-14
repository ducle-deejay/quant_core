from __future__ import annotations

from methodica.alpha_miner.runner import run_alpha_miner

instrument_id = "VN30F1M.HNX"
commission = "22750 VND"
slippage_ticks = 1
horizon = 10
seeds = (
    "(ewma(close, 50) - ewma(close, 100)) / ewm_std(ts_delta(close, 5), 100)",
    "ts_delta(close, 100) / ewm_std(ts_delta(close, 5), 100)",
    "-ts_delta(close, 3) / ewm_std(ts_delta(close, 1), 20)",
    "-(close - ts_mean(close, 300)) / ts_std(close, 300)",
    "(close - ts_min(low, 600)) / (ts_max(high, 600) - ts_min(low, 600)) - 0.5",
    "(ewma(close, 180) - ewma(close, 390) - ewma(ewma(close, 180) - ewma(close, 390), 135)) / ewm_std(ts_delta(close, 15), 390)",
    "ewma(ts_delta(close, 5), 70) / ewma(abs(ts_delta(close, 5)), 70)",
    "-ewma((2 * close - ts_max(high, 5) - ts_min(low, 5)) / (ts_max(high, 5) - ts_min(low, 5) + 0.1), 25)",
    "ts_delta(close, 50) / ewm_std(ts_delta(close, 5), 100) * ts_mean(volume, 5) / ts_mean(volume, 300)",
    "ts_corr(ts_delta(close, 30), ts_mean(volume, 30), 600)",
)
max_correlation = 0.7
pairs = 8
random_seed = 0
population_size = 25
generations = 20
max_depth = 3
tournament_size = 3
elite_size = 2
output_dir = "tmp/alpha_miner"

if __name__ == "__main__":
    run_alpha_miner(
        instrument_id=instrument_id,
        commission=commission,
        slippage_ticks=slippage_ticks,
        horizon=horizon,
        seeds=seeds,
        max_correlation=max_correlation,
        pairs=pairs,
        random_seed=random_seed,
        population_size=population_size,
        generations=generations,
        max_depth=max_depth,
        tournament_size=tournament_size,
        elite_size=elite_size,
        output_dir=output_dir,
    )
