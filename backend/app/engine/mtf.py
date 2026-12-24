"""Higher-timeframe confirmation and the target table (spec §4).

A higher timeframe "confirms" a trade when it carries a confirmed divergence in
the same direction that is recent (within ``context_bars`` of the signal) and
not invalidated by a close through the divergence pivot. Only the highest
confirming timeframe counts — multipliers are never stacked.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .divergence import detect_divergences
from .models import BEARISH, BULLISH, Candle, Divergence
from .pivots import find_pivots
from .rsi import rsi_series

TARGET_R = {
    "none": 5.0,
    "M3": 6.0,
    "M15": 10.0,
    "M30": 12.0,
    "H1": 15.0,
    "H4": 25.0,
}

TF_ORDER = ("M3", "M15", "M30", "H1", "H4")


@dataclass(slots=True)
class Confirmation:
    timeframe: str
    target_r: float
    divergence: Divergence | None = None


def target_for(timeframe: str) -> float:
    return TARGET_R.get(timeframe, TARGET_R["none"])


def timeframe_confirms(candles: Sequence[Candle], direction: str, *,
                       rsi_period: int = 6, lookback: int = 4,
                       context_bars: int = 6) -> Divergence | None:
    """Newest valid divergence on this timeframe in ``direction``, or None.

    "Valid" means: confirmed, still the current swing of its kind (no later
    pivot has replaced it), inside the signal's time context, and not
    invalidated by a close through the divergence pivot.
    """
    if len(candles) < rsi_period + 4:
        return None
    rsi = rsi_series([c.close for c in candles], rsi_period)
    divergences = detect_divergences(candles, rsi, lookback=lookback)

    last_index = len(candles) - 1
    floor_index = last_index - context_bars
    wanted_kind = "low" if direction == BULLISH else "high"

    epochs = [c.epoch for c in candles]
    pivots = find_pivots(rsi, epochs, 1, 1)
    latest_pivot = max((p.index for p in pivots if p.kind == wanted_kind), default=-1)

    best: Divergence | None = None
    for divergence in divergences:
        if divergence.direction != direction:
            continue
        if divergence.cur.index < floor_index:
            continue
        if divergence.cur.index != latest_pivot:
            continue
        if is_invalidated(candles, divergence):
            continue
        if best is None or divergence.cur.index > best.cur.index:
            best = divergence
    return best


def is_invalidated(candles: Sequence[Candle], divergence: Divergence) -> bool:
    """A bullish divergence dies on a close below its price pivot (and vice versa)."""
    after = candles[divergence.confirmed_index:]
    if divergence.direction == BULLISH:
        return any(c.close < divergence.price_cur for c in after)
    if divergence.direction == BEARISH:
        return any(c.close > divergence.price_cur for c in after)
    return False


def best_confirmation(series: dict[str, Sequence[Candle]], direction: str, *,
                      rsi_period: int = 6, lookback: int = 4,
                      context_bars: int = 6) -> Confirmation:
    """Highest confirming timeframe among M3..H4 (or ``none``)."""
    chosen = "none"
    chosen_div: Divergence | None = None
    for timeframe in TF_ORDER:
        candles = series.get(timeframe) or []
        divergence = timeframe_confirms(
            candles, direction, rsi_period=rsi_period, lookback=lookback,
            context_bars=context_bars,
        )
        if divergence is not None:
            chosen, chosen_div = timeframe, divergence
    return Confirmation(timeframe=chosen, target_r=target_for(chosen), divergence=chosen_div)


def direction_of(divergence_type: str) -> str:
    return BULLISH if "bullish" in divergence_type else BEARISH
