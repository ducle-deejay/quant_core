import math
from statistics import NormalDist

import numpy as np
import pandas as pd

from methodica.common.resampling import bars_per_day
from methodica.core.forecast_statistics import forecast_statistics
from methodica.core.signal_processor import orthogonalize
from methodica.instruments.vn30f1m import VN30F1M_MARKET


EULER_MASCHERONI = 0.5772156649015329
NANOS_PER_YEAR = pd.Timedelta(days=365.25).value


def ic(signal, fwd_ret):
    return signal.corr(fwd_ret)


def rank_ic(signal, fwd_ret):
    return signal.corr(fwd_ret, method="spearman")


def ic_tstat(signal, fwd_ret, horizon):
    n_independent = pd.concat([signal, fwd_ret], axis=1).dropna().shape[0] / horizon
    return ic(signal, fwd_ret) * np.sqrt(n_independent)


def directional_accuracy(signal, fwd_ret):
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


def turnover(position, trading_days_per_year=VN30F1M_MARKET.trading_days_per_year):
    traded = position.diff().fillna(position).abs().sum()
    ts = position.index.asi8
    dt = np.diff(ts, append=ts[-1])
    avg_abs_position = (position.abs() * dt).sum() / dt.sum()
    years = dt.sum() / NANOS_PER_YEAR
    return traded / 2 / avg_abs_position / years / trading_days_per_year


def residual_tstat(signal, fwd_ret, horizon, pool):
    if pool is None or pool.empty:
        return ic_tstat(signal, fwd_ret, horizon)
    residual = orthogonalize(signal, pool)
    if not residual.std() > 0:
        return 0.0
    return ic_tstat(residual, fwd_ret, horizon) * residual.std() / signal[residual.index].std()


def residual_ic_tstat(signal, fwd_ret, horizon, pool):
    if pool is None or pool.empty:
        return ic_tstat(signal, fwd_ret, horizon)
    residual = orthogonalize(signal, pool)
    if not residual.std() > 0:
        return 0.0
    return ic_tstat(residual, fwd_ret, horizon)


def sharpe_per_period(returns):
    std = returns.std()
    return returns.mean() / std if std > 0 else 0.0


def expected_max_sharpe(sharpes):
    if len(sharpes) < 2:
        return 0.0
    normal = NormalDist()
    trials = len(sharpes)
    expected_max_standard_normal = (1 - EULER_MASCHERONI) * normal.inv_cdf(
        1 - 1 / trials
    ) + EULER_MASCHERONI * normal.inv_cdf(1 - 1 / (trials * math.e))
    return float(np.std(sharpes, ddof=1)) * expected_max_standard_normal


def deflated_sharpe(returns, expected_max):
    sharpe = sharpe_per_period(returns)
    skew, kurtosis = returns.skew(), returns.kurt() + 3
    variance = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if not variance > 0:
        return 0.0
    return NormalDist().cdf(
        (sharpe - expected_max) * math.sqrt(len(returns) - 1) / math.sqrt(variance)
    )


def alpha_metrics(
    signal, fwd_ret, close, horizon, multiplier, cost_per_contract, pool=None, market=VN30F1M_MARKET
):
    oriented = (signal * np.sign(ic(signal, fwd_ret))).reindex(close.index)
    net = forecast_statistics(
        oriented,
        close,
        bars_per_day("1-MINUTE", market.sessions),
        multiplier,
        cost_per_contract,
        horizon_bars=horizon,
        trading_days_per_year=market.trading_days_per_year,
    )
    metrics = {
        "IC": ic(signal, fwd_ret),
        "Rank IC": rank_ic(signal, fwd_ret),
        "t-stat": ic_tstat(signal, fwd_ret, horizon),
        "Directional accuracy": directional_accuracy(signal, fwd_ret),
        "ICIR": ic_ir(signal, fwd_ret),
        "Turnover": turnover(signal, market.trading_days_per_year),
        "Net Sharpe": next(
            value for key, value in net.items() if key.startswith("Sharpe Ratio (IC-based")
        ),
    }
    if pool is not None:
        residual = orthogonalize(signal, pool)
        corr = pool_corr(signal, pool).abs()
        metrics |= {
            "Residual IC": ic(residual, fwd_ret) if residual.std() > 0 else 0.0,
            "Residual t-stat": residual_tstat(signal, fwd_ret, horizon, pool),
            "Max corr": corr.max(),
            "Closest alpha": corr.idxmax(),
        }
    return metrics
