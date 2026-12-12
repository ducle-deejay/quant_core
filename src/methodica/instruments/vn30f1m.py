from __future__ import annotations

from datetime import time

from methodica.instruments.definition import MarketDefinition
from methodica.instruments.sessions import TradingSessions


VN30F1M_SESSIONS = TradingSessions(
    timezone="Asia/Ho_Chi_Minh",
    continuous=((time(9, 0), time(11, 30)), (time(13, 0), time(14, 30))),
    closing_auction=time(14, 45),
)

VN30F1M_MARKET = MarketDefinition(
    sessions=VN30F1M_SESSIONS, trading_days_per_year=252, fee_basis="contract"
)
