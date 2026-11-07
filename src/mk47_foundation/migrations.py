from __future__ import annotations
from copy import deepcopy

SUPPORTED_SCHEMA_VERSIONS = {"Candle": {"1.0.0"}, "Pivot": {"1.0.0"}, "Swing": {"1.0.0"}, "MSS": {"1.0.0"}, "BOS": {"1.0.0"}, "LiquidityEvent": {"1.0.0"}, "DivergenceEvent": {"1.0.0"}, "Signal": {"1.0.0"}, "ConfirmationEvent": {"1.0.0"}, "VirtualTrade": {"1.0.0"}, "PerformanceRecord": {"1.0.0"}}

def assert_supported(kind: str, version: str) -> None:
    if version not in SUPPORTED_SCHEMA_VERSIONS.get(kind, set()):
        raise ValueError(f"unsupported {kind} schemaVersion: {version}")

def migrate_record(kind: str, record: dict, target_version: str = "1.0.0") -> dict:
    """Explicit, idempotent migration entrypoint; no implicit semantic changes."""
    source_version = record.get("schemaVersion")
    assert_supported(kind, source_version)
    assert_supported(kind, target_version)
    migrated = deepcopy(record)
    migrated["schemaVersion"] = target_version
    migrated["migratedFromSchemaVersion"] = source_version if source_version != target_version else migrated.get("migratedFromSchemaVersion")
    return migrated
