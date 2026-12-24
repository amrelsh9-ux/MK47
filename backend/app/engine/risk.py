"""Risk management: fixed-balance risk limit, stop distance, lot sizing.

Spec §5–§7. The limit is always ``fixed_balance × risk_percent`` — never equity,
never floating P/L. A trade whose *minimum* tradable lot would risk more than the
limit is rejected instead of being rounded down.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .models import BEARISH, BULLISH, Candle


@dataclass(slots=True)
class LotDecision:
    lot: float
    risk_cash: float
    rejected: bool
    reason: str = ""

    @property
    def ok(self) -> bool:
        return not self.rejected and self.lot > 0


def risk_limit(fixed_balance: float, risk_percent: float = 2.0) -> float:
    return round(max(0.0, fixed_balance) * risk_percent / 100.0, 8)


def stop_price(direction: str, candle: Candle, buffer_ratio: float = 0.25) -> float:
    """Stop just outside the confirmation candle plus a 25% range buffer."""
    buffer = candle.range * buffer_ratio
    if direction == BULLISH:
        return candle.low - buffer
    if direction == BEARISH:
        return candle.high + buffer
    raise ValueError(f"unknown direction {direction!r}")


def stop_distance(direction: str, entry: float, sl: float) -> float:
    distance = (entry - sl) if direction == BULLISH else (sl - entry)
    return max(0.0, distance)


def target_price(direction: str, entry: float, sl_distance: float, target_r: float) -> float:
    if direction == BULLISH:
        return entry + sl_distance * target_r
    return entry - sl_distance * target_r


def floor_to_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    steps = math.floor(value / step + 1e-9)
    return round(steps * step, 10)


def size_position(limit: float, sl_distance: float, value_per_point: float,
                  min_lot: float, max_lot: float, lot_step: float) -> LotDecision:
    """Largest lot whose loss at the stop stays inside the risk limit."""
    if sl_distance <= 0:
        return LotDecision(0.0, 0.0, True, "invalid stop distance")
    if value_per_point <= 0:
        return LotDecision(0.0, 0.0, True, "unknown point value")
    if limit <= 0:
        return LotDecision(0.0, 0.0, True, "risk limit is zero")

    risk_per_lot = sl_distance * value_per_point
    raw_lot = limit / risk_per_lot
    lot = floor_to_step(min(raw_lot, max_lot), lot_step)

    if lot < min_lot:
        risk_at_min = round(min_lot * risk_per_lot, 4)
        return LotDecision(
            0.0, risk_at_min, True,
            f"min lot {min_lot} risks {risk_at_min:.4f} > limit {limit:.4f}",
        )

    # Guard against float drift pushing us a hair above the limit.
    while lot > 0 and lot * risk_per_lot > limit + 1e-9:
        lot = round(lot - lot_step, 10) if lot_step > 0 else 0.0

    if lot < min_lot:
        return LotDecision(0.0, lot * risk_per_lot, True, "lot below broker minimum")

    return LotDecision(lot=lot, risk_cash=round(lot * risk_per_lot, 8), rejected=False)


def open_risk(positions) -> float:
    return round(sum(p.risk_cash for p in positions), 8)
