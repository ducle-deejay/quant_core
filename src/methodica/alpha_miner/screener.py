import ast
import logging
import warnings

import numpy as np
import pandas as pd

from methodica.alpha_miner.pool import bonferroni_threshold
from methodica.alpha_miner.pool import fit_signal
from methodica.common.dataset import load_instrument
from methodica.common.dataset import load_market
from methodica.core.costs import cost_per_contract
from methodica.core.dsl.rewriter import negate
from methodica.core.metrics import alpha_metrics


logger = logging.getLogger(__name__)


def orient(alpha, test_statistic):
    return alpha if test_statistic >= 0 else ast.unparse(negate(ast.parse(alpha, mode="eval")))


def _standardized_columns(alphas, sampled_signals):
    values = np.column_stack([np.asarray(sampled_signals[alpha], dtype=float) for alpha in alphas])
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        values = (values - np.nanmean(values, axis=0)) / np.nanstd(values, axis=0)
    return np.nan_to_num(values)


def cluster_sizes(alphas, sampled_signals, max_correlation):
    values = _standardized_columns(alphas, sampled_signals)
    leaders, sizes = [], {}
    for column, column_values in enumerate(values.T):
        for leader in leaders:
            if abs(column_values @ values[:, leader]) / len(values) >= max_correlation:
                sizes[alphas[leader]] += 1
                break
        else:
            leaders.append(column)
            sizes[alphas[column]] = 1
    return sizes


def screen_alphas(test_statistics, sampled_signals, max_correlation, threshold):
    ranked = [
        alpha
        for alpha, test_statistic in sorted(
            test_statistics.items(), key=lambda item: abs(item[1]), reverse=True
        )
        if abs(test_statistic) > threshold
    ]
    sizes = cluster_sizes(ranked, sampled_signals, max_correlation) if ranked else {}
    return pd.DataFrame(
        {
            "alpha": list(sizes),
            "test_statistic": [test_statistics[alpha] for alpha in sizes],
            "cluster_size": list(sizes.values()),
        }
    )


def sampled_signals(signals, horizon):
    return {alpha: signal.iloc[::horizon].copy() for alpha, signal in signals.items()}


def accepted_clusters(test_statistics, kept_signals, max_correlation):
    threshold = bonferroni_threshold(len(test_statistics))
    accepted = screen_alphas(test_statistics, kept_signals, max_correlation, threshold)
    logger.info(
        "screen_done alphas_tested=%d bonferroni_threshold=%.2f accepted=%d",
        len(test_statistics),
        threshold,
        len(accepted),
    )
    return {
        f"cluster_{number}": orient(alpha, test_statistic)
        for number, (alpha, test_statistic) in enumerate(
            zip(accepted.alpha, accepted.test_statistic), 1
        )
    }


def cluster_performance(
    clusters, bars, in_fit, fwd_ret, horizon, instrument_id, commission, slippage
):
    multiplier = load_instrument(instrument_id)["multiplier"]
    market = load_market(instrument_id)
    cost = cost_per_contract(commission, slippage, multiplier, market, bars.close)
    signals = pd.DataFrame(
        {cluster: fit_signal(alpha, bars, in_fit) for cluster, alpha in clusters.items()}
    )
    result = {}
    for cluster, alpha in clusters.items():
        others = signals.drop(columns=cluster)
        metrics = alpha_metrics(
            signals[cluster],
            fwd_ret,
            bars.close,
            horizon,
            multiplier,
            cost,
            None if others.empty else others,
            market,
        )
        performance = {
            name: value if isinstance(value, str) else float(value)
            for name, value in metrics.items()
        }
        result[cluster] = {"formula": alpha, "performance": performance}
        logger.info(
            'alpha_accepted cluster=%s t_stat=%.2f net_sharpe=%.2f alpha="%s"',
            cluster,
            performance["t-stat"],
            performance["Net Sharpe"],
            alpha,
        )
    return result
