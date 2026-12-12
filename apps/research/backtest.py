from __future__ import annotations

from nautilus_bridge.backtest.runner import run_backtest


output_dir = "tmp/directional"
alphas = {
    "ema_cross_5m": "(ewma(close, 50) - ewma(close, 100)) / ewm_std(ts_delta(close, 5), 100)",
}
volatility_model = "apps/research/volatility_models/rolling_std_vn30f1m.py"

instrument_id = "VN30F1M.HNX"
timeframe = "30-MINUTE"
start = "2018-09-25"
end = "2026"
book_size = "100_000_000 VND"
commission = "22750 VND"
horizon = 1
risk_aversion = 2.36

run_backtest(
    instrument_id=instrument_id,
    timeframe=timeframe,
    start=start,
    end=end,
    book_size=book_size,
    commission=commission,
    alphas=alphas,
    volatility_model=volatility_model,
    horizon=horizon,
    risk_aversion=risk_aversion,
    strategy_id="VN30F1M-V1",
    single_contract_sizing=True,
    output_dir=output_dir,
    show_tearsheet=True
)
