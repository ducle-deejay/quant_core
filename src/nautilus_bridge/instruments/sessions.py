from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import pandas as pd


END_OF_DAY = time.max
MINUTES_PER_DAY = 24 * 60


@dataclass(frozen=True)
class TradingSessions:
    timezone: str
    continuous: tuple[tuple[time, time], ...]
    closing_auction: time | None = None

    def session_minute_mask(self, timestamps: pd.Series) -> pd.Series:
        minutes = self._local_minutes(timestamps)
        mask = pd.Series(False, index=timestamps.index)
        if self.closing_auction is not None:
            mask |= minutes.eq(minute_of_day(self.closing_auction))
        for start, end in self.continuous:
            mask |= minutes.ge(minute_of_day(start)) & minutes.lt(minute_of_day(end))
        return mask

    def is_closing_auction(self, timestamp: pd.Timestamp) -> bool:
        if self.closing_auction is None:
            return False
        local = timestamp.tz_convert(self.timezone)
        return local.hour * 60 + local.minute == minute_of_day(self.closing_auction)

    def _local_minutes(self, timestamps: pd.Series) -> pd.Series:
        local = timestamps.dt.tz_convert(self.timezone)
        return local.dt.hour * 60 + local.dt.minute


def minute_of_day(value: time) -> int:
    if value == END_OF_DAY:
        return MINUTES_PER_DAY
    return value.hour * 60 + value.minute
