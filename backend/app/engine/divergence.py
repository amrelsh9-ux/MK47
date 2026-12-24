"""RSI divergence detection — all four types, compared against the last four
reference pivots of the same kind.

Comparison rule (spec §2):
  * keep the newest 4 confirmed RSI pivots of the same kind,
  * compare the current pivot independently with *each* of them,
  * every match yields its own divergence (never only the newest one),
  * the divergence exists from the close of the pivot's confirmation bar.
"""
from __future__ import annotations

from typing import Sequence

from .models import (
    BEARISH, BULLISH, Candle, Divergence, HIDDEN_BEARISH, HIDDEN_BULLISH,
    Pivot, REGULAR_BEARISH, REGULAR_BULLISH,
)
from .pivots import find_pivots


def detect_divergences(candles: Sequence[Candle], rsi: Sequence[float | None],
                       lookback: int = 4, left: int = 1, right: int = 1) -> list[Divergence]:
    """Every divergence present in the (closed) series, oldest first."""
    if len(candles) < 3:
        return []
    epochs = [c.epoch for c in candles]
    pivots = find_pivots(rsi, epochs, left=left, right=right)
    return detect_from_pivots(pivots, candles, lookback=lookback, right=right)


def detect_from_pivots(pivots: Sequence[Pivot], candles: Sequence[Candle],
                       lookback: int = 4, right: int = 1) -> list[Divergence]:
    """Same comparison, starting from pivots you already have."""
    highs = [p for p in pivots if p.kind == "high"]
    lows = [p for p in pivots if p.kind == "low"]

    results: list[Divergence] = []
    results.extend(_scan(highs, candles, lookback, right))
    results.extend(_scan(lows, candles, lookback, right))
    results.sort(key=lambda d: (d.cur.epoch, d.ref.epoch))
    return results


def _scan(pivots: Sequence[Pivot], candles: Sequence[Candle], lookback: int,
          right: int) -> list[Divergence]:
    out: list[Divergence] = []
    for index, cur in enumerate(pivots):
        if cur.index >= len(candles):
            continue
        start = max(0, index - lookback)
        for ref in pivots[start:index]:
            found = classify(cur, ref, candles)
            if found is not None:
                out.append(found)
    return out


def classify(cur: Pivot, ref: Pivot, candles: Sequence[Candle]) -> Divergence | None:
    """Compare one pivot pair and return the divergence type, if any."""
    cur_candle = candles[cur.index]
    ref_candle = candles[ref.index]

    if cur.kind == "low":
        price_cur, price_ref = cur_candle.low, ref_candle.low
        kind = "low"
    else:
        price_cur, price_ref = cur_candle.high, ref_candle.high
        kind = "high"

    rsi_cur, rsi_ref = cur.value, ref.value

    if kind == "low":
        if price_cur < price_ref and rsi_cur > rsi_ref:
            divergence_type, direction = REGULAR_BULLISH, BULLISH
        elif price_cur > price_ref and rsi_cur < rsi_ref:
            divergence_type, direction = HIDDEN_BULLISH, BULLISH
        else:
            return None
    else:
        if price_cur > price_ref and rsi_cur < rsi_ref:
            divergence_type, direction = REGULAR_BEARISH, BEARISH
        elif price_cur < price_ref and rsi_cur > rsi_ref:
            divergence_type, direction = HIDDEN_BEARISH, BEARISH
        else:
            return None

    return Divergence(
        kind=kind,
        divergence_type=divergence_type,
        direction=direction,
        cur=cur,
        ref=ref,
        price_cur=price_cur,
        price_ref=price_ref,
        rsi_cur=rsi_cur,
        rsi_ref=rsi_ref,
        confirmed_index=cur.index + 1,
    )


def divergences_confirmed_at(divergences: Sequence[Divergence], index: int) -> list[Divergence]:
    """Divergences whose confirmation bar is exactly ``index`` (no repainting)."""
    return [d for d in divergences if d.confirmed_index == index]
