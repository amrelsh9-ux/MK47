"""Gate 2 deterministic candle-by-candle replay primitives."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Iterable

from .canonical import sha256_hex
from .ids import uuid7
from .schemas import Candle

REPLAY_SCHEMA_VERSION = "1.0.0"

class ReplayState(str, Enum):
    READY = "Ready"
    RUNNING = "Running"
    PAUSED = "Paused"
    COMPLETED = "Completed"
    RESET = "Reset"
    FAILED = "Failed"

@dataclass(frozen=True)
class DataPolicy:
    duplicate: str = "reject"       # reject | skip
    out_of_order: str = "reject"    # reject | sort
    missing: str = "mark_gap"       # mark_gap | reject
    invalid_ohlc: str = "reject"    # reject
    incomplete: str = "reject"      # reject
    timeframe_seconds: int = 60
    version: str = "1.0.0"

@dataclass(frozen=True)
class ReplayStep:
    sequence: int
    candle: dict[str, Any]
    available_candle_count: int
    step_id: str
    status: str = "Processed"
    gap_before_seconds: int = 0


def _replay_candle_key(candle: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        candle["asset"],
        candle["timeframe"],
        candle["candleTime"].astimezone(timezone.utc).isoformat(),
        candle["provider"],
    )

@dataclass(frozen=True)
class ReplayCheckpoint:
    next_index: int
    processed_count: int
    state: ReplayState
    result_count: int

@dataclass
class ReplaySession:
    candles: tuple[dict[str, Any], ...]
    data_policy: DataPolicy = field(default_factory=DataPolicy)
    asset: str | None = None
    timeframe: str | None = None
    from_timestamp: datetime | None = None
    replay_session_id: str = field(default_factory=uuid7)
    state: ReplayState = ReplayState.READY
    cursor: int = 0
    _prepared: tuple[dict[str, Any], ...] = field(init=False, default=())
    _results: list[ReplayStep] = field(init=False, default_factory=list)
    _checkpoint: ReplayCheckpoint | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        if self.data_policy.timeframe_seconds <= 0:
            raise ValueError("timeframe_seconds must be positive")
        self._prepared = self._prepare(self.candles)
        self.cursor = 0

    def _prepare(self, candles: Iterable[dict[str, Any]]) -> tuple[dict[str, Any], ...]:
        selected: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str, str]] = set()
        previous: datetime | None = None
        for raw in candles:
            candle = dict(raw)
            try:
                Candle.validate(candle)
            except ValueError:
                if self.data_policy.invalid_ohlc == "reject":
                    raise
                continue
            if self.asset and candle["asset"] != self.asset:
                continue
            if self.timeframe and candle["timeframe"] != self.timeframe:
                continue
            stamp = candle["candleTime"].astimezone(timezone.utc)
            if self.from_timestamp and stamp < self.from_timestamp.astimezone(timezone.utc):
                continue
            key = (candle["provider"], candle["asset"], candle["timeframe"], stamp.isoformat())
            if key in seen:
                if self.data_policy.duplicate == "skip":
                    continue
                raise ValueError(f"duplicate candle: {key}")
            if previous is not None and stamp <= previous and self.data_policy.out_of_order == "reject":
                raise ValueError("out-of-order candle")
            seen.add(key)
            previous = stamp
            selected.append(candle)
        if self.data_policy.out_of_order == "sort":
            selected.sort(key=_replay_candle_key)
        return tuple(selected)

    @property
    def results(self) -> tuple[ReplayStep, ...]:
        return tuple(self._results)

    @property
    def checkpoint(self) -> ReplayCheckpoint:
        return ReplayCheckpoint(self.cursor, len(self._results), self.state, len(self._results))

    def _make_step(self, index: int) -> ReplayStep:
        candle = self._prepared[index]
        current = candle["candleTime"].astimezone(timezone.utc)
        gap = 0
        if index:
            previous = self._prepared[index - 1]["candleTime"].astimezone(timezone.utc)
            delta = int((current - previous).total_seconds())
            if delta > self.data_policy.timeframe_seconds:
                gap = delta - self.data_policy.timeframe_seconds
                if self.data_policy.missing == "reject":
                    raise ValueError(f"missing candle gap: {gap} seconds")
        payload = {"sequence": index, "candle": candle, "gapBeforeSeconds": gap}
        return ReplayStep(index, candle, index + 1, sha256_hex(payload), "DataGap" if gap else "Processed", gap)

    def step(self) -> ReplayStep | None:
        if self.state in {ReplayState.COMPLETED, ReplayState.FAILED}:
            return None
        if self.cursor >= len(self._prepared):
            self.state = ReplayState.COMPLETED
            return None
        self.state = ReplayState.RUNNING
        try:
            result = self._make_step(self.cursor)
        except Exception:
            self.state = ReplayState.FAILED
            raise
        self._results.append(result)
        self.cursor += 1
        self._checkpoint = self.checkpoint
        if self.cursor >= len(self._prepared):
            self.state = ReplayState.COMPLETED
        return result

    def pause(self) -> None:
        if self.state not in {ReplayState.READY, ReplayState.RUNNING, ReplayState.PAUSED}:
            raise ValueError(f"cannot pause from {self.state}")
        self.state = ReplayState.PAUSED
        self._checkpoint = self.checkpoint

    def resume(self) -> None:
        if self.state not in {ReplayState.READY, ReplayState.PAUSED}:
            raise ValueError(f"cannot resume from {self.state}")
        self.state = ReplayState.RUNNING

    def reset(self) -> None:
        self.cursor = 0
        self._results.clear()
        self._checkpoint = None
        self.state = ReplayState.RESET

    def run(self, on_step: Callable[[ReplayStep], None] | None = None) -> tuple[ReplayStep, ...]:
        if self.state == ReplayState.PAUSED:
            self.resume()
        while self.cursor < len(self._prepared):
            step = self.step()
            if step is not None and on_step:
                on_step(step)
        return self.results

    def restore(self, checkpoint: ReplayCheckpoint) -> None:
        if not 0 <= checkpoint.next_index <= len(self._prepared):
            raise ValueError("checkpoint cursor is outside this session")
        self.cursor = checkpoint.next_index
        self._results = list(self._results[:checkpoint.result_count])
        self.state = ReplayState.PAUSED
