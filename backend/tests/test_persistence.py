"""Persistence: signal ids are unique, open trades survive a restart."""
import time

from app.db import Database
from app.engine.models import Signal
from app.engine.positions import build_position


def signal_record(signal_id="abc123"):
    return {
        "id": signal_id,
        "symbol": "R_100",
        "timeframe": "M1",
        "direction": "bullish",
        "divergence_type": "regular_bullish",
        "cur_pivot_epoch": 1000,
        "ref_pivot_epoch": 400,
        "price_cur": 99.0,
        "price_ref": 100.0,
        "rsi_cur": 25.0,
        "rsi_ref": 20.0,
        "confirmation_epoch": 1060,
        "htf": "M15",
        "target_r": 10.0,
        "status": "executed",
        "reason": "opened",
        "created_at": time.time(),
    }


def test_signal_id_is_stable_and_unique():
    first = Signal.make_id("R_100", "M1", "regular_bullish", 1000, 400)
    second = Signal.make_id("R_100", "M1", "regular_bullish", 1000, 400)
    other = Signal.make_id("R_100", "M1", "regular_bullish", 1000, 340)
    assert first == second
    assert first != other


def test_duplicate_signal_is_rejected(tmp_path):
    db = Database(str(tmp_path / "test.db"))
    assert db.insert_signal(signal_record()) is True
    assert db.insert_signal(signal_record()) is False
    assert db.signal_exists("abc123")
    assert len(db.recent_signals()) == 1


def test_open_trades_are_restored(tmp_path):
    db = Database(str(tmp_path / "test.db"))
    trade_id = db.insert_trade({
        "signal_id": "abc123", "symbol": "R_100", "direction": "bullish",
        "divergence_type": "regular_bullish", "entry_price": 100.0, "lot": 0.5,
        "risk_cash": 1.9, "sl": 96.2, "tp": 119.0, "initial_sl": 96.2,
        "initial_sl_distance": 3.8, "target_r": 5.0, "htf": "none",
        "value_per_point": 1.0, "secured": 0, "trailing": 0,
        "trailing_distance": 0.0, "status": "open", "broker_ref": "paper",
        "opened_at": time.time(),
    })
    restored = db.open_trades()
    assert len(restored) == 1
    position = build_position(restored[0])
    assert position.trade_id == trade_id
    assert position.initial_sl_distance == 3.8

    db.update_trade(trade_id, {"status": "closed", "pnl": 5.0})
    assert db.open_trades() == []
