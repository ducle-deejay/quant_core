import math

import numpy as np
import pandas as pd

from methodica.common.resampling import bars_per_day
from methodica.core.forecast_statistics import TRADING_DAYS_PER_YEAR
from methodica.core.forecast_statistics import forecast_statistics
from methodica.core.metrics import turnover


def closed_position_pnls(contracts, close, multiplier, cost_per_contract):
    held = contracts.shift(1, fill_value=0.0)
    direction_changed = np.sign(contracts) != np.sign(held)
    position_id = ((contracts != 0) & direction_changed).cumsum()
    held_position_id = position_id.shift(1, fill_value=0)
    closed_contracts = held.abs().where((held != 0) & direction_changed, 0.0)
    opened_contracts = (contracts - held).abs() - closed_contracts
    pnl = pd.concat(
        [
            pd.DataFrame(
                {
                    "position_id": held_position_id,
                    "pnl": held * close.diff().fillna(0) * multiplier
                    - closed_contracts * cost_per_contract,
                }
            ),
            pd.DataFrame(
                {"position_id": position_id, "pnl": -opened_contracts * cost_per_contract}
            ),
        ]
    )
    return pnl[pnl.position_id > 0].groupby("position_id").pnl.sum().tolist()


def sharpe_ratio(returns, trading_days_per_year):
    std = returns.std()
    return returns.mean() / std * math.sqrt(trading_days_per_year) if std > 0 else 0.0


def returns_volatility(returns, trading_days_per_year):
    return returns.std() * math.sqrt(trading_days_per_year)


def max_drawdown(returns):
    wealth = (1 + returns).cumprod()
    return (wealth / wealth.cummax() - 1).min()


def win_rate(realized_pnls):
    return float(np.mean(np.array(realized_pnls) > 0)) if realized_pnls else 0.0


def performance_statistics(
    results, forecast_col, book_size, timeframe, horizon, multiplier, cost_per_contract
):
    equity = (book_size + results.net_pnl.fillna(0).cumsum()).tz_convert("UTC")
    days = pd.date_range(
        equity.index[0].normalize(), equity.index[-1].normalize(), freq="D", tz="UTC"
    )
    daily_returns = (
        equity.groupby(equity.index.normalize())
        .last()
        .reindex(days)
        .ffill()
        .fillna(book_size)
        .pct_change()
        .fillna(0)
    )
    trading_days = TRADING_DAYS_PER_YEAR
    stats_forecast = forecast_statistics(
        results[forecast_col],
        results.close,
        bars_per_day(timeframe),
        multiplier,
        cost_per_contract,
        horizon_bars=horizon,
        trading_days_per_year=trading_days,
    )
    realized_pnls = closed_position_pnls(
        results.contracts, results.close, multiplier, cost_per_contract
    )
    stats = {
        "Total Net PnL": results.net_pnl.sum(),
        f"Sharpe Ratio (Realized, {trading_days} days)": sharpe_ratio(daily_returns, trading_days),
        **stats_forecast,
        "Average (Return)": daily_returns.mean(),
        f"Returns Volatility ({trading_days} days)": returns_volatility(
            daily_returns, trading_days
        ),
        "Turnover (round trips per day)": turnover(results.contracts),
        "Win Rate": win_rate(realized_pnls),
        "Max Drawdown": max_drawdown(daily_returns),
    }

    return pd.Series(
        {
            name: f"{float(value):,.0f}" if name == "Total Net PnL" else f"{float(value):,.4f}"
            for name, value in stats.items()
        }
    )
