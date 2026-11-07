from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable
from .canonical import sha256_hex
from .schemas import Candle

DATASET_SCHEMA_VERSION = "1.0.0"
DATASET_HASH_INCLUDED_FIELDS = ("asset", "provider", "timeframe", "candleTime", "open", "high", "low", "close", "volume")
DATASET_HASH_EXCLUDED_FIELDS = ("downloadedAt", "runtimeId", "dataSnapshotId")


def _candle_key(c: dict[str, Any]) -> tuple[str, str, str, str]:
    t = c["candleTime"].astimezone(timezone.utc).isoformat(timespec="microseconds")
    return (c["asset"], c["timeframe"], t, c["provider"])

@dataclass(frozen=True)
class DataSnapshot:
    dataset_id: str
    data_snapshot_id: str
    candles: tuple[dict[str, Any], ...]
    data_version: str = "1.0.0"
    data_quality_status: str = "Valid"
    schema_version: str = DATASET_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != DATASET_SCHEMA_VERSION: raise ValueError("unsupported data snapshot schemaVersion")
        ordered = tuple(sorted(self.candles, key=_candle_key))
        for candle in ordered: Candle.validate(candle)
        object.__setattr__(self, "candles", ordered)
        if not ordered: raise ValueError("data snapshot cannot be empty")

    @property
    def dataset_hash(self) -> str:
        records = []
        for c in self.candles:
            records.append({field: c[field] for field in DATASET_HASH_INCLUDED_FIELDS if field in c})
        return sha256_hex(records)

    def manifest(self) -> dict[str, Any]:
        first, last = self.candles[0]["candleTime"], self.candles[-1]["candleTime"]
        return {"schemaVersion": self.schema_version, "datasetId": self.dataset_id, "dataSnapshotId": self.data_snapshot_id, "datasetHash": self.dataset_hash, "provider": self.candles[0]["provider"], "asset": self.candles[0]["asset"], "timeframe": self.candles[0]["timeframe"], "startTime": first, "endTime": last, "candleCount": len(self.candles), "dataVersion": self.data_version, "dataQualityStatus": self.data_quality_status}
