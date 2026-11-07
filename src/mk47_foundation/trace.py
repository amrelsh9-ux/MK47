from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from .ids import uuid7
from .temporal import require_utc

TRACE_SCHEMA_VERSION = "1.0.0"

@dataclass(frozen=True)
class DebugTrace:
    engine: str
    rule_id: str
    input_references: tuple[str, ...]
    pass_fail: str
    failure_reason: str | None
    configuration_hash: str
    data_snapshot_id: str
    algorithm_version: str
    asset: str | None = None
    timeframe: str | None = None
    market_time: datetime | None = None
    received_at: datetime | None = None
    trace_created_at: datetime | None = None
    event_references: tuple[str, ...] = ()
    parent_event: str | None = None
    trace_id: str = ""
    schema_version: str = TRACE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.trace_id: object.__setattr__(self, "trace_id", uuid7())
        if self.schema_version != TRACE_SCHEMA_VERSION: raise ValueError("unsupported trace schemaVersion")
        if self.pass_fail not in {"Pass", "Fail"}: raise ValueError("pass_fail must be Pass or Fail")
        if self.pass_fail == "Fail" and not self.failure_reason: raise ValueError("failure_reason required for failed trace")
        for name in ("market_time", "received_at", "trace_created_at"):
            value = getattr(self, name)
            if value is not None: require_utc(value, name)

    def as_dict(self) -> dict[str, Any]:
        return {"traceId": self.trace_id, "traceSchemaVersion": self.schema_version, "engine": self.engine, "ruleId": self.rule_id, "inputReferences": list(self.input_references), "eventReferences": list(self.event_references), "parentEvent": self.parent_event, "passFail": self.pass_fail, "failureReason": self.failure_reason, "asset": self.asset, "timeframe": self.timeframe, "marketTime": self.market_time, "receivedAt": self.received_at, "traceCreatedAt": self.trace_created_at, "algorithmVersion": self.algorithm_version, "configurationHash": self.configuration_hash, "dataSnapshotId": self.data_snapshot_id}
