from datetime import datetime, timezone, timedelta
import pytest

from mk47_foundation import *
from mk47_foundation.configuration import HASH_EXCLUDED_FIELDS
from mk47_foundation.dataset import DATASET_HASH_EXCLUDED_FIELDS
from mk47_foundation.ids import validate_uuid
from mk47_foundation.schemas import Candle

T0 = datetime(2024, 1, 1, tzinfo=timezone.utc)

def candle(**overrides):
    value = {"schemaVersion":"1.0.0", "asset":"XAUUSD", "provider":"fixture", "timeframe":"M1", "candleTime":T0, "open":100.0, "high":105.0, "low":95.0, "close":102.0, "volume":10}
    value.update(overrides)
    return value

def config(**overrides):
    value = dict(configuration_id="xauusd", configuration_version="1", algorithm_version="a1", strategy_version="s2", data_policy_version="d1", timeframe_configuration={"M1":60}, indicator_configuration={"rsiLength":6}, risk_configuration={"riskPercent":1}, execution_policy_version="e1")
    value.update(overrides)
    return ConfigurationSnapshot(**value)

def event(**overrides):
    value = {"schemaVersion":"1.0.0", "eventId":"logical", "eventInstanceId":uuid7(), "eventType":"MSS", "asset":"XAUUSD", "provider":"fixture", "timeframe":"M1", "candleTime":T0, "detectedAt":T0+timedelta(minutes=1), "source":"fixture", "payload":{"direction":"bullish"}, "status":"Confirmed", "algorithmVersion":"a1", "configurationHash":"h", "dataSnapshotId":"snap"}
    value.update(overrides)
    return value

def test_schema_versions_and_required_fields():
    assert Candle.validate(candle())["asset"] == "XAUUSD"
    with pytest.raises(ValueError, match="schemaVersion"):
        Candle.validate(candle(schemaVersion="2.0.0"))
    with pytest.raises(ValueError, match="missing"):
        Candle.validate({"schemaVersion":"1.0.0"})

def test_canonical_configuration_hash_is_order_independent_and_exclusions_are_documented():
    a, b = config(), config(indicator_configuration={"rsiLength":6})
    assert a.configuration_hash == b.configuration_hash
    assert "createdAt" in HASH_EXCLUDED_FIELDS
    assert config(indicator_configuration={"rsiLength":7}).configuration_hash != a.configuration_hash

def test_dataset_hash_uses_actual_content_and_is_order_independent():
    a = DataSnapshot("d", "snap", (candle(), candle(candleTime=T0+timedelta(minutes=1))))
    b = DataSnapshot("d", "snap2", (candle(candleTime=T0+timedelta(minutes=1)), candle()))
    assert a.dataset_hash == b.dataset_hash
    assert "downloadedAt" in DATASET_HASH_EXCLUDED_FIELDS
    changed = DataSnapshot("d", "snap", (candle(close=103.0),))
    assert changed.dataset_hash != a.dataset_hash
    assert a.manifest()["candleCount"] == 2

def test_uuid7_and_logical_event_identity_are_distinct():
    first, second = uuid7(), uuid7()
    assert first != second and validate_uuid(first) and validate_uuid(second)
    assert logical_event_id("MSS", "XAUUSD", "M1", T0.isoformat(), "payload") == logical_event_id("MSS", "XAUUSD", "M1", T0.isoformat(), "payload")

def test_event_store_is_idempotent_and_requires_confirmation_parent():
    store = EventStore(); first = event()
    assert store.append(first) is True
    assert store.append(first) is False
    with pytest.raises(ValueError, match="parent"):
        store.append(event(eventType="ConfirmationEvent"))

def test_temporal_integrity_blocks_pivot_lookahead():
    assert pivot_available(T0, 2, 60, T0 + timedelta(minutes=2))
    with pytest.raises(ValueError, match="before"):
        assert_no_lookahead(T0, 2, 60, T0 + timedelta(minutes=1))
    assert_no_lookahead(T0, 2, 60, T0 + timedelta(minutes=2))

def test_debug_trace_is_structured_and_failure_reason_is_required():
    trace = DebugTrace(engine="structure", rule_id="MSS-001", input_references=("candle:1",), pass_fail="Pass", failure_reason=None, configuration_hash="c", data_snapshot_id="d", algorithm_version="a1", market_time=T0, trace_created_at=T0)
    assert validate_uuid(trace.trace_id)
    with pytest.raises(ValueError, match="failure_reason"):
        DebugTrace(engine="structure", rule_id="MSS-001", input_references=(), pass_fail="Fail", failure_reason=None, configuration_hash="c", data_snapshot_id="d", algorithm_version="a1")

def test_invalid_ohlc_is_rejected():
    with pytest.raises(ValueError, match="OHLC"):
        Candle.validate(candle(high=90.0))
