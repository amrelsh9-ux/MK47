"""Divergence engine: four types, last-four comparison, no repainting."""
import pytest

from app.engine.divergence import (
    classify, detect_divergences, detect_from_pivots, divergences_confirmed_at,
)
from app.engine.models import (
    Candle, Pivot, REGULAR_BEARISH, REGULAR_BULLISH, HIDDEN_BEARISH, HIDDEN_BULLISH,
)
from app.engine.pivots import find_pivots
from app.engine.rsi import rsi_series


def make_candles(lows, highs=None):
    out = []
    for i, low in enumerate(lows):
        high = highs[i] if highs else low + 1.0
        out.append(Candle(i * 60, low, high, low, (low + high) / 2))
    return out


def low_pivot(index, value):
    return Pivot(index=index, value=value, kind="low", epoch=index * 60)


def high_pivot(index, value):
    return Pivot(index=index, value=value, kind="high", epoch=index * 60)


# -- the four types ---------------------------------------------------------

def test_regular_bullish():
    candles = make_candles([100, 100, 100, 100, 100, 95, 100])
    found = classify(low_pivot(5, 25.0), low_pivot(2, 20.0), candles)
    assert found is not None
    assert found.divergence_type == REGULAR_BULLISH
    assert found.direction == "bullish"


def test_hidden_bullish():
    candles = make_candles([100, 100, 100, 100, 100, 105, 100])
    found = classify(low_pivot(5, 18.0), low_pivot(2, 20.0), candles)
    assert found is not None
    assert found.divergence_type == HIDDEN_BULLISH


def test_regular_bearish():
    candles = make_candles([100] * 7, highs=[110, 110, 110, 110, 110, 115, 110])
    found = classify(high_pivot(5, 30.0), high_pivot(2, 40.0), candles)
    assert found is not None
    assert found.divergence_type == REGULAR_BEARISH
    assert found.direction == "bearish"


def test_hidden_bearish():
    candles = make_candles([100] * 7, highs=[110, 110, 110, 110, 110, 105, 110])
    found = classify(high_pivot(5, 45.0), high_pivot(2, 40.0), candles)
    assert found is not None
    assert found.divergence_type == HIDDEN_BEARISH


def test_no_divergence_when_both_move_together():
    candles = make_candles([100, 100, 100, 100, 100, 95, 100])
    assert classify(low_pivot(5, 15.0), low_pivot(2, 20.0), candles) is None


# -- comparison with the last four pivots -----------------------------------

def test_compares_against_all_four_reference_pivots():
    pivots = [low_pivot(0, 10.0), low_pivot(2, 20.0), low_pivot(4, 30.0),
              low_pivot(6, 40.0), low_pivot(8, 45.0)]
    # index 8 is the lowest price, every reference pivot has a higher one
    prices = [100, 0, 101, 0, 102, 0, 103, 0, 99]
    candles = make_candles(prices)
    found = detect_from_pivots(pivots, candles, lookback=4)
    refs = sorted(d.ref.index for d in found)
    assert refs == [0, 2, 4, 6]
    assert all(d.divergence_type == REGULAR_BULLISH for d in found)


def test_lookback_limits_to_four_most_recent():
    prices = [100, 0, 101, 0, 102, 0, 103, 0, 104, 0, 99]
    pivots = [low_pivot(0, 10.0), low_pivot(2, 15.0), low_pivot(4, 20.0),
              low_pivot(6, 25.0), low_pivot(8, 30.0), low_pivot(10, 35.0)]
    found = detect_from_pivots(pivots, make_candles(prices), lookback=4)
    refs = sorted(d.ref.index for d in found)
    assert refs == [2, 4, 6, 8]  # the oldest pivot (0) falls outside the window


# -- no repainting ----------------------------------------------------------

def _series():
    closes = [
        100, 101, 102, 103, 104, 105, 106,
        104, 102, 100, 98, 97, 96,
        97, 98, 99, 100, 101, 102,
        101.4, 100.9, 101.3, 100.6, 100.0, 100.4, 99.6, 98.9, 98.4, 98.8,
        98.1, 97.5, 96.9, 97.2, 96.5, 95.9, 95.4, 95.8, 95.2, 95.9,
    ]
    return [Candle(i * 60, c, c + 0.2, c - 0.2, c) for i, c in enumerate(closes)]


def _divergences(candles):
    rsi = rsi_series([c.close for c in candles], 6)
    return detect_divergences(candles, rsi, lookback=4)


def test_bullish_divergence_on_lower_low_with_higher_rsi():
    found = [d for d in _divergences(_series()) if d.direction == "bullish"]
    assert found, "expected a bullish divergence"
    latest = max(found, key=lambda d: d.cur.index)
    assert latest.price_cur < latest.price_ref
    assert latest.rsi_cur > latest.rsi_ref
    assert latest.divergence_type == REGULAR_BULLISH


def test_divergence_is_absent_before_its_confirmation_bar():
    candles = _series()
    found = [d for d in _divergences(candles) if d.direction == "bullish"]
    target = max(found, key=lambda d: d.cur.index)
    confirm = target.confirmed_index

    before = _divergences(candles[:confirm])          # right bar still forming
    assert not [d for d in before if d.cur.index == target.cur.index]

    at_close = _divergences(candles[:confirm + 1])     # right bar closed
    assert [d for d in at_close if d.cur.index == target.cur.index]


def test_confirmed_at_matches_last_bar_only():
    candles = _series()
    found = _divergences(candles)
    last = len(candles) - 1
    fresh = divergences_confirmed_at(found, last)
    assert fresh, "a divergence should be confirmed on the final close"
    assert all(d.confirmed_index == last for d in fresh)


def test_detection_is_stable_as_history_grows():
    """A divergence found at bar N must be identical when more bars arrive."""
    candles = _series()
    found = _divergences(candles)
    target = max(found, key=lambda d: d.cur.index)
    prefix = _divergences(candles[: target.confirmed_index + 1])
    same = [d for d in prefix if d.cur.index == target.cur.index]
    assert len(same) == 1
    assert same[0].rsi_cur == pytest.approx(target.rsi_cur)
    assert same[0].price_cur == pytest.approx(target.price_cur)
