"""Pivot detection: 1 left / 1 right, confirmed only after the right bar."""
from app.engine.pivots import find_pivots, last_confirmed_index


def test_detects_high_and_low():
    values = [10, 30, 20, 5, 25]
    epochs = [i * 60 for i in range(len(values))]
    pivots = find_pivots(values, epochs, 1, 1)
    kinds = {(p.index, p.kind) for p in pivots}
    assert (1, "high") in kinds
    assert (3, "low") in kinds


def test_pivot_needs_right_bar():
    # The peak is the last bar: no right neighbour yet, so it is not a pivot.
    values = [10, 20, 30]
    epochs = [0, 60, 120]
    assert find_pivots(values, epochs, 1, 1) == []


def test_ties_are_not_pivots():
    values = [10, 20, 20, 10]
    epochs = [0, 60, 120, 180]
    assert find_pivots(values, epochs, 1, 1) == []


def test_confirmation_index_is_right_bar():
    values = [10, 30, 20]
    epochs = [0, 60, 120]
    pivot = find_pivots(values, epochs, 1, 1)[0]
    assert pivot.index == 1
    assert pivot.confirmed_index == 2


def test_last_confirmed_index_ignores_unclosed():
    values = [10, 30, 20, 40]
    epochs = [0, 60, 120, 180]
    pivots = find_pivots(values, epochs, 1, 1)
    # Pivot at index 2 is confirmed by the close of bar 3.
    assert last_confirmed_index(pivots, last_bar_index=3, right=1) == 2
    # With only bars 0..2 closed, that pivot is not usable yet.
    assert last_confirmed_index(pivots, last_bar_index=2, right=1) == 1
