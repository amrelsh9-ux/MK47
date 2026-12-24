"""Wilder's RSI, computed over closed candles only."""
from __future__ import annotations

from typing import Sequence


def rsi_series(closes: Sequence[float], period: int = 6) -> list[float | None]:
    """Return RSI aligned to ``closes`` (None until the period is warmed up).

    Uses Wilder's smoothing, which is what Deriv's RSI(6) indicator uses.
    """
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out

    gain = 0.0
    loss = 0.0
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        if delta >= 0:
            gain += delta
        else:
            loss -= delta

    avg_gain = gain / period
    avg_loss = loss / period
    out[period] = _value(avg_gain, avg_loss)

    for i in range(period + 1, n):
        delta = closes[i] - closes[i - 1]
        up = delta if delta > 0 else 0.0
        down = -delta if delta < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + up) / period
        avg_loss = (avg_loss * (period - 1) + down) / period
        out[i] = _value(avg_gain, avg_loss)
    return out


def _value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def last_rsi(closes: Sequence[float], period: int = 6) -> float | None:
    series = rsi_series(closes, period)
    return series[-1] if series else None
