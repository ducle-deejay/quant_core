import numpy as np
import pandas as pd
from nautilus_trader.model import Money

from methodica.core.dsl import compute
from nautilus_bridge.alphas.session_resampling import bars_per_day
from nautilus_bridge.analyzer.forecast_statistics import forecast_statistics
from nautilus_bridge.analyzer.statistics import NANOS_PER_YEAR, TRADING_DAYS_PER_YEAR
from nautilus_bridge.backtest.sample_split import sample_window


def compute_signal(expression, minute_bars):
    with np.errstate(all="ignore"):
        return compute(expression, minute_bars).replace([np.inf, -np.inf], np.nan)


def forward_return(close, horizon):
    return close.pct_change(horizon).shift(-horizon)


def fit_mask(index, horizon):
    fit_start, fit_end = sample_window("FIT")
    realized_at = index.to_series().shift(-horizon)
    return ((index >= fit_start) & (realized_at < fit_end)).to_numpy()


def cost_per_contract(commission, slippage, multiplier):
    return Money.from_str(commission).as_double() + slippage * multiplier


def ic(signal, fwd_ret):
    return signal.corr(fwd_ret)


def ic_tstat(signal, fwd_ret, horizon):
    n_independent = pd.concat([signal, fwd_ret], axis=1).dropna().shape[0] / horizon
    return ic(signal, fwd_ret) * np.sqrt(n_independent)


def hit_rate(signal, fwd_ret):
    pair = pd.concat([np.sign(signal), np.sign(fwd_ret)], axis=1).dropna()
    pair = pair[(pair.iloc[:, 0] != 0) & (pair.iloc[:, 1] != 0)]
    return (pair.iloc[:, 0] == pair.iloc[:, 1]).mean()


def ic_ir(signal, fwd_ret):
    pair = pd.concat({"signal": signal, "fwd_ret": fwd_ret}, axis=1).dropna()
    z = (pair - pair.mean()) / pair.std()
    ics = (z.signal * z.fwd_ret).groupby(z.index.normalize()).mean()
    return ics.mean() / ics.std()


def pool_corr(signal, pool):
    return pool.corrwith(signal)


def turnover(position):
    traded = position.diff().fillna(position).abs().sum()
    ts = position.index.asi8
    dt = np.diff(ts, append=ts[-1])
    avg_abs_position = (position.abs() * dt).sum() / dt.sum()
    years = dt.sum() / NANOS_PER_YEAR
    return traded / 2 / avg_abs_position / years / TRADING_DAYS_PER_YEAR


def orthogonalize(signal, pool):
    rows = signal.notna() & pool.notna().all(axis=1)
    X = np.column_stack([np.ones(rows.sum()), pool[rows]])
    beta = np.linalg.lstsq(X, signal[rows], rcond=None)[0]
    return signal[rows] - X @ beta


def alpha_metrics(signal, fwd_ret, close, horizon, multiplier, cost_per_contract, pool=None):
    z = (signal - signal.mean()) / signal.std()
    oriented = (z * np.sign(ic(signal, fwd_ret))).reindex(close.index)
    net = forecast_statistics(oriented, close, bars_per_day("1-MINUTE"), multiplier, cost_per_contract, horizon_bars=horizon)
    metrics = {
        "IC": ic(signal, fwd_ret),
        "t-stat": ic_tstat(signal, fwd_ret, horizon),
        "Hit rate": hit_rate(signal, fwd_ret),
        "ICIR": ic_ir(signal, fwd_ret),
        "Turnover": turnover(z),
        "Net Sharpe": next(value for key, value in net.items() if key.startswith("Sharpe Ratio (IC-based")),
    }
    if pool is not None:
        residual = orthogonalize(signal, pool)
        corr = pool_corr(signal, pool).abs()
        metrics |= {
            "Residual IC": ic(residual, fwd_ret),
            "Residual t-stat": ic_tstat(residual, fwd_ret, horizon),
            "Max corr": corr.max(),
            "Closest alpha": corr.idxmax(),
        }
    return metrics
