"""Position lifecycle: 3R breakeven, fixed-distance trailing, SL/TP hits.

Each position is managed completely independently — no per-symbol limits, and a
long never blocks a short on the same asset (spec §10).
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import BEARISH, BULLISH, Position


@dataclass(slots=True)
class PositionEvent:
    kind: str            # "sl" | "close"
    price: float = 0.0
    reason: str = ""


def exit_price(position: Position, bid: float, ask: float) -> float:
    """Price you actually get when closing: sell at bid, buy back at ask."""
    return bid if position.direction == BULLISH else ask


def advance(position: Position, bid: float, ask: float, *, secure_r: float = 3.0,
            trailing_divisor: float = 3.0) -> list[PositionEvent]:
    """Apply one quote to a position and return the actions to perform."""
    mark = exit_price(position, bid, ask)
    position.last_price = mark
    events: list[PositionEvent] = []

    # 1. Stop / target hits come first — a gap must never be managed away.
    if position.direction == BULLISH:
        if mark <= position.sl:
            events.append(PositionEvent("close", position.sl, "sl"))
            return events
        if mark >= position.tp:
            events.append(PositionEvent("close", position.tp, "tp"))
            return events
    else:
        if mark >= position.sl:
            events.append(PositionEvent("close", position.sl, "sl"))
            return events
        if mark <= position.tp:
            events.append(PositionEvent("close", position.tp, "tp"))
            return events

    # 2. Secure the trade at 3R: stop to breakeven, trailing armed.
    if not position.secured and position.r_multiple(mark) >= secure_r:
        breakeven = position.entry_price
        if _improves(position, breakeven):
            position.sl = breakeven
            events.append(PositionEvent("sl", breakeven, "breakeven"))
        position.secured = True
        position.trailing = True
        position.trailing_distance = position.initial_sl_distance / trailing_divisor

    # 3. Fixed-distance trailing, only after the trade is secured.
    if position.trailing and position.trailing_distance > 0:
        if position.direction == BULLISH:
            candidate = mark - position.trailing_distance
        else:
            candidate = mark + position.trailing_distance
        if _improves(position, candidate):
            position.sl = candidate
            events.append(PositionEvent("sl", candidate, "trailing"))

    return events


def _improves(position: Position, candidate: float) -> bool:
    """Trailing only tightens: long stops rise, short stops fall."""
    if position.direction == BULLISH:
        return candidate > position.sl + 1e-12 and candidate < position.tp
    return candidate < position.sl - 1e-12 and candidate > position.tp


def build_position(trade_row: dict) -> Position:
    return Position(
        trade_id=int(trade_row["id"]),
        signal_id=trade_row.get("signal_id") or "",
        symbol=trade_row["symbol"],
        direction=trade_row["direction"],
        entry_price=float(trade_row["entry_price"]),
        lot=float(trade_row["lot"]),
        risk_cash=float(trade_row["risk_cash"]),
        sl=float(trade_row["sl"]),
        tp=float(trade_row["tp"]),
        initial_sl=float(trade_row["initial_sl"]),
        initial_sl_distance=float(trade_row["initial_sl_distance"]),
        value_per_point=float(trade_row["value_per_point"] or 1.0),
        target_r=float(trade_row["target_r"] or 5.0),
        htf=trade_row.get("htf") or "none",
        divergence_type=trade_row.get("divergence_type") or "",
        opened_at=float(trade_row["opened_at"] or 0.0),
        secured=bool(trade_row.get("secured")),
        trailing=bool(trade_row.get("trailing")),
        trailing_distance=float(trade_row.get("trailing_distance") or 0.0),
        last_price=float(trade_row.get("entry_price") or 0.0),
    )


def describe(position: Position) -> dict:
    mark = position.last_price or position.entry_price
    return {
        "trade_id": position.trade_id,
        "symbol": position.symbol,
        "direction": position.direction,
        "entry": position.entry_price,
        "lot": position.lot,
        "risk": position.risk_cash,
        "sl": position.sl,
        "tp": position.tp,
        "price": mark,
        "pnl": round(position.unrealized(mark), 4),
        "r": round(position.r_multiple(mark), 3),
        "secured": position.secured,
        "trailing": position.trailing,
        "htf": position.htf,
        "divergence_type": position.divergence_type,
        "opened_at": position.opened_at,
    }


__all__ = ["PositionEvent", "advance", "build_position", "describe", "exit_price",
           "BEARISH", "BULLISH"]
