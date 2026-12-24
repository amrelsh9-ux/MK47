"""Shared data structures for the MK47 signal / execution engines."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

BULLISH = "bullish"
BEARISH = "bearish"

REGULAR_BULLISH = "regular_bullish"
REGULAR_BEARISH = "regular_bearish"
HIDDEN_BULLISH = "hidden_bullish"
HIDDEN_BEARISH = "hidden_bearish"

DIVERGENCE_LABELS = {
    REGULAR_BULLISH: "Regular Bullish",
    REGULAR_BEARISH: "Regular Bearish",
    HIDDEN_BULLISH: "Hidden Bullish",
    HIDDEN_BEARISH: "Hidden Bearish",
}

BULLISH_TYPES = {REGULAR_BULLISH, HIDDEN_BULLISH}
BEARISH_TYPES = {REGULAR_BEARISH, HIDDEN_BEARISH}


@dataclass(slots=True)
class Candle:
    epoch: int          # open time of the candle (UTC seconds)
    open: float
    high: float
    low: float
    close: float

    @property
    def range(self) -> float:
        return max(0.0, self.high - self.low)

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.open, self.high, self.low, self.close)


@dataclass(slots=True)
class Pivot:
    index: int          # index of the pivot bar inside the series
    value: float        # RSI value at the pivot
    kind: str           # "high" | "low"
    epoch: int          # bar open time

    @property
    def confirmed_index(self) -> int:
        return self.index + 1


@dataclass(slots=True)
class Divergence:
    kind: str                 # "high" | "low"
    divergence_type: str      # one of the four types
    direction: str            # bullish | bearish
    cur: Pivot
    ref: Pivot
    price_cur: float
    price_ref: float
    rsi_cur: float
    rsi_ref: float
    confirmed_index: int      # bar index whose close confirms the pivot

    @property
    def confirmed_epoch(self) -> int:
        return self.cur.epoch


@dataclass(slots=True)
class Signal:
    signal_id: str
    symbol: str
    direction: str
    divergence_type: str
    timeframe: str
    cur_pivot_epoch: int
    ref_pivot_epoch: int
    price_cur: float
    price_ref: float
    rsi_cur: float
    rsi_ref: float
    confirmation_epoch: int
    htf: str = "none"
    target_r: float = 5.0
    created_at: float = 0.0

    @staticmethod
    def make_id(symbol: str, timeframe: str, divergence_type: str,
                cur_epoch: int, ref_epoch: int) -> str:
        raw = f"{symbol}|{timeframe}|{divergence_type}|{cur_epoch}|{ref_epoch}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


@dataclass(slots=True)
class Quote:
    symbol: str
    bid: float
    ask: float
    epoch: float = 0.0

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread(self) -> float:
        return max(0.0, self.ask - self.bid)


@dataclass
class Position:
    """One independently managed open trade."""

    trade_id: int
    signal_id: str
    symbol: str
    direction: str
    entry_price: float
    lot: float
    risk_cash: float
    sl: float
    tp: float
    initial_sl: float
    initial_sl_distance: float
    value_per_point: float
    target_r: float
    htf: str
    divergence_type: str
    opened_at: float
    secured: bool = False
    trailing: bool = False
    trailing_distance: float = 0.0
    last_price: float = 0.0
    realized_pnl: float = 0.0

    @property
    def sign(self) -> int:
        return 1 if self.direction == BULLISH else -1

    def unrealized(self, exit_price: float) -> float:
        return (exit_price - self.entry_price) * self.sign * self.lot * self.value_per_point

    def r_multiple(self, exit_price: float) -> float:
        if self.initial_sl_distance <= 0:
            return 0.0
        return (exit_price - self.entry_price) * self.sign / self.initial_sl_distance


@dataclass
class EngineEvent:
    kind: str                  # "sl" | "close" | "error"
    trade_id: int
    price: float = 0.0
    reason: str = ""
    meta: dict = field(default_factory=dict)
