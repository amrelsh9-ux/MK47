"""Pivot detection with 1-left / 1-right strength.

A pivot is only *confirmed* once the bar to its right has closed, so a pivot at
index ``i`` becomes tradable on the close of bar ``i + 1``. Nothing here ever
looks forward past that confirmation bar, which is what prevents repainting.
"""
from __future__ import annotations

from typing import Sequence

from .models import Pivot


def find_pivots(values: Sequence[float | None], epochs: Sequence[int],
                left: int = 1, right: int = 1) -> list[Pivot]:
    """Return every confirmed RSI pivot, in chronological order.

    ``values`` are RSI readings aligned to ``epochs`` (candle open times).
    A pivot needs strictly higher (or lower) values on both sides; ties are not
    pivots.
    """
    pivots: list[Pivot] = []
    n = len(values)
    for i in range(left, n - right):
        value = values[i]
        if value is None:
            continue
        neighbours: list[float] = []
        ok = True
        for offset in range(1, left + 1):
            neighbour = values[i - offset]
            if neighbour is None:
                ok = False
                break
            neighbours.append(neighbour)
        if not ok:
            continue
        for offset in range(1, right + 1):
            neighbour = values[i + offset]
            if neighbour is None:
                ok = False
                break
            neighbours.append(neighbour)
        if not ok:
            continue

        if all(value > n_value for n_value in neighbours):
            pivots.append(Pivot(index=i, value=value, kind="high", epoch=epochs[i]))
        elif all(value < n_value for n_value in neighbours):
            pivots.append(Pivot(index=i, value=value, kind="low", epoch=epochs[i]))
    return pivots


def last_confirmed_index(pivots: Sequence[Pivot], last_bar_index: int,
                         right: int = 1) -> int:
    """Index of the newest pivot whose confirmation bar has already closed."""
    limit = last_bar_index - right
    for pivot in reversed(pivots):
        if pivot.index <= limit:
            return pivot.index
    return -1
