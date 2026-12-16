from __future__ import annotations

from datetime import time

from methodica.core.costs import money_amount
from methodica.instruments.definition import MarketDefinition
from methodica.instruments.price_increments import price_increment_series
from methodica.instruments.sessions import TradingSessions


VN30F1M_SESSIONS = TradingSessions(
    timezone="Asia/Ho_Chi_Minh",
    continuous=((time(9, 0), time(11, 30)), (time(13, 0), time(14, 30))),
    closing_auction=time(14, 45),
)


def vn30f1m_trading_costs(instrument, close, *, commission, slippage_ticks=0, margin_init=None):
    price_increment = price_increment_series(instrument["price_increments"], close.index)
    cost_per_contract = (
        money_amount(commission) + slippage_ticks * price_increment * instrument["multiplier"]
    )
    return cost_per_contract, instrument["margin_init"] if margin_init is None else margin_init


VN30F1M_MARKET = MarketDefinition(
    sessions=VN30F1M_SESSIONS,
    trading_days_per_year=252,
    trading_costs=vn30f1m_trading_costs,
)
