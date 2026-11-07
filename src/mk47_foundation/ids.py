"""ID contracts. UUIDv7 is implemented locally to avoid a runtime dependency."""
from __future__ import annotations

import secrets
import time
import uuid


def uuid7() -> str:
    """Return an RFC 9562 UUIDv7 string with millisecond time ordering."""
    timestamp_ms = int(time.time() * 1000)
    if timestamp_ms >= 1 << 48:
        raise OverflowError("UUIDv7 timestamp overflow")
    value = (timestamp_ms << 80) | (0x7 << 76)
    value |= secrets.randbits(76)
    value &= ~(0x3 << 62)
    value |= 0x2 << 62
    return str(uuid.UUID(int=value))


def logical_event_id(event_type: str, asset: str, timeframe: str, anchor_time: str, payload_hash: str) -> str:
    """Stable logical identity; distinct occurrences use event_instance_id."""
    raw = "|".join((event_type, asset, timeframe, anchor_time, payload_hash))
    return "evt_" + uuid.uuid5(uuid.NAMESPACE_URL, raw).hex


def processing_key(event_type: str, asset: str, timeframe: str, candle_time: str, payload_hash: str) -> str:
    return "proc_" + uuid.uuid5(uuid.NAMESPACE_URL, "|".join((event_type, asset, timeframe, candle_time, payload_hash))).hex


def validate_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError, TypeError):
        return False
