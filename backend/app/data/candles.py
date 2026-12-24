"""Candle helpers shared by every data source."""
from __future__ import annotations

from typing import Iterable, Sequence

from ..engine.models import Candle

TF_SECONDS = {
    "M1": 60,
    "M3": 180,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
}


def aggregate(candles: Sequence[Candle], seconds: int) -> list[Candle]:
    """Roll 60s candles up into a higher timeframe, aligned to the epoch grid."""
    if seconds <= 60:
        return list(candles)
    buckets: dict[int, list[Candle]] = {}
    for candle in candles:
        key = (candle.epoch // seconds) * seconds
        buckets.setdefault(key, []).append(candle)
    out: list[Candle] = []
    for key in sorted(buckets):
        group = buckets[key]
        out.append(Candle(
            epoch=key,
            open=group[0].open,
            high=max(c.high for c in group),
            low=min(c.low for c in group),
            close=group[-1].close,
        ))
    return out


def to_rows(candles: Iterable[Candle]) -> list[tuple]:
    return [(c.epoch, c.open, c.high, c.low, c.close) for c in candles]


def trim(candles: list[Candle], keep: int) -> list[Candle]:
    return candles[-keep:] if len(candles) > keep else candles
