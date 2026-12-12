from __future__ import annotations

from nautilus_bridge.backtest.runner import run_backtest


output_dir = "tmp/crypto_directional"
alphas = {
    "ema_cross": "(ewma(close, 50) - ewma(close, 100)) / ts_std(ts_delta(close, 1), 100)",
}
volatility_model = "apps/research/volatility_models/rolling_std.py"

instrument_id = "SOLUSDT-PERP.BINANCE"
start = "2024"
end = "2025"
book_size = "100 USDT"
horizon = 10
risk_aversion = 1
leverage = 5
maker_fee = 0.0002
taker_fee = 0.0005
slippage_ticks = 1

run_backtest(
    instrument_id=instrument_id,
    start=start,
    end=end,
    book_size=book_size,
    alphas=alphas,
    volatility_model=volatility_model,
    horizon=horizon,
    risk_aversion=risk_aversion,
    leverage=leverage,
    maker_fee=maker_fee,
    taker_fee=taker_fee,
    slippage_ticks=slippage_ticks,
    strategy_id="SOLUSDT-V1",
    output_dir=output_dir,
    show_tearsheet=True,
)
