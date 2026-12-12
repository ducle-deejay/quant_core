import numpy as np

from methodica.core.forecast import BPS


INCREMENT_DECIMALS = 9


def optimal_position(refined_forecast, predicted_volatility, risk_aversion):
    return (refined_forecast / BPS) / (2 * risk_aversion * predicted_volatility**2)


def target_contracts(position, close, book_size, multiplier, margin_init, size_increment=1.0):
    increments = np.round(
        position * book_size / (close * multiplier) / size_increment, INCREMENT_DECIMALS
    )
    max_increments = np.floor(
        np.round(
            book_size / (close * multiplier * margin_init) / size_increment, INCREMENT_DECIMALS
        )
    )
    return (
        np.trunc(increments).clip(-max_increments, max_increments).fillna(0) * size_increment + 0.0
    )
