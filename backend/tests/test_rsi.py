"""RSI(6) — Wilder smoothing, closed values only."""
import pytest

from app.engine.rsi import last_rsi, rsi_series


def test_warmup_is_none():
    series = rsi_series([1, 2, 3, 4, 5, 6], period=6)
    assert series[:6] == [None] * 6


def test_known_wilder_value():
    # deltas: +1 +1 -1 +1 +1 -1 => avg gain 4/6, avg loss 2/6 => RS 2 => 66.67
    series = rsi_series([10, 11, 12, 11, 12, 13, 12], period=6)
    assert series[6] == pytest.approx(66.6667, abs=1e-3)


def test_smoothing_next_bar():
    series = rsi_series([10, 11, 12, 11, 12, 13, 12, 13], period=6)
    # avg gain (0.6667*5+1)/6, avg loss (0.3333*5)/6 => RS 2.6 => 72.22
    assert series[7] == pytest.approx(72.2222, abs=1e-3)


def test_all_gains_is_100():
    assert last_rsi([float(i) for i in range(12)], 6) == 100.0


def test_all_losses_is_zero():
    assert last_rsi([float(20 - i) for i in range(12)], 6) == 0.0


def test_flat_series_is_neutral():
    assert last_rsi([5.0] * 12, 6) == 50.0
