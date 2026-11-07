from __future__ import annotations
from datetime import datetime, timezone, timedelta

TEMPORAL_SCHEMA_VERSION = "1.0.0"

def require_utc(value: datetime, field: str = "timestamp") -> datetime:
    if value.tzinfo is None: raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(timezone.utc)

def pivot_available(pivot_time: datetime, right_confirmation_bars: int, timeframe_seconds: int, available_at: datetime) -> bool:
    if right_confirmation_bars < 0 or timeframe_seconds <= 0: raise ValueError("invalid pivot confirmation configuration")
    expected = require_utc(pivot_time) + timedelta(seconds=right_confirmation_bars * timeframe_seconds)
    return require_utc(available_at) >= expected

def assert_no_lookahead(pivot_time: datetime, right_confirmation_bars: int, timeframe_seconds: int, detected_at: datetime) -> None:
    if not pivot_available(pivot_time, right_confirmation_bars, timeframe_seconds, detected_at):
        raise ValueError("Pivot detected before right confirmation bars were available")
