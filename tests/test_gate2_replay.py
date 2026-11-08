from datetime import datetime, timedelta, timezone
import pytest

from mk47_foundation import DataPolicy, ReplaySession, ReplayState

T0 = datetime(2024, 1, 1, tzinfo=timezone.utc)

def candle(minute, close=102.0):
    return {"schemaVersion":"1.0.0", "asset":"XAUUSD", "provider":"fixture", "timeframe":"M1", "candleTime":T0 + timedelta(minutes=minute), "open":100.0, "high":105.0, "low":95.0, "close":close, "volume":10}

def test_replay_is_candle_by_candle_and_step_ids_are_deterministic():
    policy = DataPolicy(out_of_order="sort")
    a = ReplaySession((candle(0), candle(1), candle(2)), data_policy=policy, replay_session_id="session-a")
    b = ReplaySession((candle(2), candle(0), candle(1)), data_policy=policy, replay_session_id="session-b")
    assert [s.step_id for s in a.run()] == [s.step_id for s in b.run()]
    assert [s.available_candle_count for s in a.results] == [1, 2, 3]
    assert a.state == ReplayState.COMPLETED

def test_replay_pause_resume_and_reset():
    session = ReplaySession((candle(0), candle(1), candle(2)))
    assert session.step().sequence == 0
    session.pause()
    assert session.state == ReplayState.PAUSED
    session.resume()
    session.run()
    assert len(session.results) == 3
    session.reset()
    assert session.state == ReplayState.RESET and session.cursor == 0 and session.results == ()

def test_replay_marks_gap_without_fabricating_a_candle():
    session = ReplaySession((candle(0), candle(2)), data_policy=DataPolicy(missing="mark_gap"))
    results = session.run()
    assert len(results) == 2
    assert results[1].status == "DataGap"
    assert results[1].gap_before_seconds == 60

def test_replay_rejects_gap_when_policy_requires_complete_series():
    with pytest.raises(ValueError, match="missing candle gap"):
        ReplaySession((candle(0), candle(2)), data_policy=DataPolicy(missing="reject")).run()

def test_replay_rejects_duplicates_and_out_of_order_input():
    with pytest.raises(ValueError, match="duplicate"):
        ReplaySession((candle(0), candle(0)))
    with pytest.raises(ValueError, match="out-of-order"):
        ReplaySession((candle(1), candle(0)))

def test_replay_filters_asset_timeframe_and_start_timestamp():
    other = {**candle(1), "asset":"EURUSD"}
    session = ReplaySession((candle(0), candle(1), other), asset="XAUUSD", timeframe="M1", from_timestamp=T0 + timedelta(minutes=1))
    assert [step.candle["candleTime"] for step in session.run()] == [T0 + timedelta(minutes=1)]

def test_replay_processes_only_information_available_at_each_step():
    seen = []
    session = ReplaySession((candle(0), candle(1), candle(2)))
    session.run(lambda step: seen.append((step.sequence, step.available_candle_count)))
    assert seen == [(0, 1), (1, 2), (2, 3)]


def test_replaying_completed_session_does_not_append_duplicate_steps():
    session = ReplaySession((candle(0), candle(1)))
    first = session.run()
    second = session.run()
    assert first == second
    assert len(session.results) == 2
