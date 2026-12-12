import pandas as pd

from methodica.common.resampling import session_bars
from methodica.core.signal_processor import compute_signal
from methodica.instruments.vn30f1m import VN30F1M_SESSIONS


def aligned_signals(alphas, src, index, sessions=VN30F1M_SESSIONS):
    minute_bars = session_bars(src, "1-MINUTE", sessions)
    signals = pd.DataFrame(
        {name: compute_signal(expression, minute_bars) for name, expression in alphas.items()}
    )
    return signals.reindex(index, method="ffill")
