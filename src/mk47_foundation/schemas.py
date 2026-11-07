"""Versioned, dependency-free Gate 1 schemas."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar

SCHEMA_VERSION = "1.0.0"
EVENT_TYPES = {"MSS", "BOS", "LiquidityEvent", "DivergenceEvent", "Signal", "ConfirmationEvent"}


def _required(data: dict[str, Any], fields: tuple[str, ...]) -> None:
    missing = [field for field in fields if field not in data]
    if missing:
        raise ValueError(f"missing required fields: {', '.join(missing)}")


def _utc(value: Any, field: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{field} must be timezone-aware datetime")


@dataclass(frozen=True)
class Schema:
    schema_version: ClassVar[str] = SCHEMA_VERSION
    kind: ClassVar[str] = "Schema"

    @classmethod
    def validate(cls, data: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise ValueError("schema value must be an object")
        if data.get("schemaVersion") != cls.schema_version:
            raise ValueError(f"unsupported {cls.kind} schemaVersion: {data.get('schemaVersion')}")
        return data


class Candle(Schema):
    kind = "Candle"
    fields = ("schemaVersion", "asset", "provider", "timeframe", "candleTime", "open", "high", "low", "close")

    @classmethod
    def validate(cls, data: dict[str, Any]) -> dict[str, Any]:
        data = super().validate(data); _required(data, cls.fields); _utc(data["candleTime"], "candleTime")
        if not data["asset"] or not data["provider"] or not data["timeframe"]: raise ValueError("asset/provider/timeframe cannot be empty")
        for field in ("open", "high", "low", "close"):
            if not isinstance(data[field], (int, float)) or isinstance(data[field], bool): raise ValueError(f"{field} must be numeric")
        if data["high"] < max(data["open"], data["close"]) or data["low"] > min(data["open"], data["close"]) or data["low"] > data["high"]:
            raise ValueError("invalid OHLC relationship")
        return data


class Event(Schema):
    fields = ("schemaVersion", "eventId", "eventInstanceId", "eventType", "asset", "provider", "timeframe", "candleTime", "detectedAt", "source", "payload", "status", "algorithmVersion", "configurationHash", "dataSnapshotId")

    @classmethod
    def validate(cls, data: dict[str, Any]) -> dict[str, Any]:
        data = super().validate(data); _required(data, cls.fields)
        if data["eventType"] not in EVENT_TYPES: raise ValueError("unsupported eventType")
        for field in ("candleTime", "detectedAt"): _utc(data[field], field)
        if not isinstance(data["payload"], dict): raise ValueError("payload must be an object")
        if data.get("status") not in {"Provisional", "Confirmed", "Invalidated", "Expired"}: raise ValueError("invalid event status")
        return data


class Pivot(Schema): kind = "Pivot"
class Swing(Schema): kind = "Swing"
class MSS(Event): kind = "MSS"
class BOS(Event): kind = "BOS"
class LiquidityEvent(Event): kind = "LiquidityEvent"
class DivergenceEvent(Event): kind = "DivergenceEvent"
class Signal(Event): kind = "Signal"
class ConfirmationEvent(Event): kind = "ConfirmationEvent"
class VirtualTrade(Event): kind = "VirtualTrade"
class PerformanceRecord(Event): kind = "PerformanceRecord"

SCHEMAS = {c.kind: c for c in (Candle, Pivot, Swing, MSS, BOS, LiquidityEvent, DivergenceEvent, Signal, ConfirmationEvent, VirtualTrade, PerformanceRecord)}


def validate(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    if kind not in SCHEMAS: raise ValueError(f"unknown schema kind: {kind}")
    return SCHEMAS[kind].validate(data)
