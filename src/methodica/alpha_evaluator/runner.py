import pandas as pd

from methodica.alpha_evaluator.analyzer import analyze
from methodica.common.dataset import load_bars, load_instrument, session_bars
from methodica.core.costs import cost_per_contract
from methodica.core.labeler import fit_target
from methodica.core.metrics import alpha_metrics
from methodica.core.signal_processor import compute_signal, standardize
from nautilus_bridge.backtest.sample_split import sample_window


def run_alpha_evaluator(*, instrument_id, alphas, commission, slippage=0.0, horizon=10, pool=None):
    multiplier = load_instrument(instrument_id).multiplier.as_double()
    cost = cost_per_contract(commission, slippage, multiplier)

    src = load_bars(instrument_id)
    bars = session_bars(src, "1-MINUTE")

    in_fit, fwd_ret = fit_target(bars, horizon)
    pool_signals = pd.DataFrame({name: standardize(compute_signal(expression, bars), in_fit) for name, expression in pool.items()})[in_fit] if pool else None

    metrics = {}
    for name, expression in alphas.items():
        signal = standardize(compute_signal(expression, bars), in_fit)[in_fit]
        others = pool_signals.drop(columns=name, errors="ignore") if pool else None
        metrics[name] = alpha_metrics(signal, fwd_ret, bars.close, horizon, multiplier, cost, others)
    metrics = pd.DataFrame(metrics).T
    analyze(metrics, *sample_window("FIT"))
    return metrics
