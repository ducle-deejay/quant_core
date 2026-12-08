from nautilus_bridge.backtest.sample_split import sample_window


def forward_return(close, horizon):
    return close.pct_change(horizon).shift(-horizon)


def fit_mask(index, horizon):
    fit_start, fit_end = sample_window("FIT")
    realized_at = index.to_series().shift(-horizon)
    return ((index >= fit_start) & (realized_at < fit_end)).to_numpy()


def fit_target(bars, horizon):
    in_fit = fit_mask(bars.index, horizon)
    return in_fit, forward_return(bars.close, horizon)[in_fit]
