from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any
from .canonical import sha256_hex
from .ids import processing_key

@dataclass
class EventStore:
    _events: dict[str, dict[str, Any]] = field(default_factory=dict)
    _processing_keys: set[str] = field(default_factory=set)

    def append(self, event: dict[str, Any]) -> bool:
        key = processing_key(event["eventType"], event["asset"], event["timeframe"], event["candleTime"].isoformat(), sha256_hex(event["payload"]))
        if key in self._processing_keys or event["eventInstanceId"] in self._events:
            return False
        parent = event.get("parentEventInstanceId")
        if event["eventType"] == "ConfirmationEvent" and not parent:
            raise ValueError("ConfirmationEvent requires parentEventInstanceId")
        self._processing_keys.add(key)
        self._events[event["eventInstanceId"]] = dict(event)
        return True

    @property
    def events(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._events.values())
