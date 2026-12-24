"""Position lifecycle: 3R breakeven, trailing, SL/TP, multi-position (spec §8–§10)."""
import pytest

from app.engine.models import Position
from app.engine.positions import advance


def make_position(direction="bullish", entry=100.0, sl=98.0, tp=110.0, trade_id=1):
    return Position(
        trade_id=trade_id,
        signal_id=f"sig-{trade_id}",
        symbol="R_100",
        direction=direction,
        entry_price=entry,
        lot=1.0,
        risk_cash=abs(entry - sl),
        sl=sl,
        tp=tp,
        initial_sl=sl,
        initial_sl_distance=abs(entry - sl),
        value_per_point=1.0,
        target_r=5.0,
        htf="none",
        divergence_type="regular_bullish",
        opened_at=0.0,
    )


def quote(price):
    return price, price + 0.1


# -- breakeven at 3R --------------------------------------------------------

def test_stop_is_not_moved_before_3r():
    position = make_position()
    events = advance(position, *quote(105.0))     # 2.5R
    assert events == []
    assert position.sl == 98.0
    assert position.secured is False
    assert position.trailing is False


def test_stop_moves_to_breakeven_at_3r_and_trailing_arms():
    position = make_position()
    events = advance(position, *quote(106.0))     # exactly 3R
    assert position.secured is True
    assert position.trailing is True
    assert position.trailing_distance == pytest.approx(2.0 / 3.0)
    kinds = [e.reason for e in events]
    assert "breakeven" in kinds
    assert any(e.kind == "sl" and e.price == pytest.approx(100.0) for e in events)


# -- trailing ---------------------------------------------------------------

def test_trailing_follows_price_at_one_third_of_initial_stop():
    position = make_position()
    advance(position, *quote(106.0))
    events = advance(position, *quote(109.0))
    expected = 109.0 - 2.0 / 3.0
    assert events and events[-1].price == pytest.approx(expected)
    assert position.sl == pytest.approx(expected)


def test_trailing_never_widens_on_a_pullback():
    position = make_position()
    advance(position, *quote(106.0))
    advance(position, *quote(109.0))
    tightened = position.sl
    events = advance(position, *quote(108.6))     # pullback, still above the stop
    assert events == []
    assert position.sl == pytest.approx(tightened)


def test_trailing_never_passes_the_target():
    position = make_position(tp=110.0)
    advance(position, *quote(106.0))
    advance(position, *quote(109.9))
    assert position.sl < position.tp


def test_short_trailing_moves_down_only():
    position = make_position(direction="bearish", entry=100.0, sl=102.0, tp=90.0)
    advance(position, 93.9, 94.0)                  # 3R
    assert position.secured is True
    first = position.sl
    advance(position, 92.0, 92.1)
    assert position.sl < first
    advance(position, 93.0, 93.1)                  # pullback must not widen
    assert position.sl < 100.0


# -- exits ------------------------------------------------------------------

def test_stop_hit_closes_at_stop():
    position = make_position()
    events = advance(position, 97.5, 97.6)
    assert len(events) == 1
    assert events[0].kind == "close"
    assert events[0].reason == "sl"
    assert events[0].price == pytest.approx(98.0)


def test_target_hit_closes_at_target():
    position = make_position()
    events = advance(position, 111.0, 111.1)
    assert len(events) == 1
    assert events[0].reason == "tp"
    assert events[0].price == pytest.approx(110.0)


def test_short_target_hit():
    position = make_position(direction="bearish", entry=100.0, sl=102.0, tp=90.0)
    events = advance(position, 89.0, 89.1)
    assert events[0].reason == "tp"
    assert events[0].price == pytest.approx(90.0)


# -- independence -----------------------------------------------------------

def test_opposite_positions_on_the_same_symbol_are_independent():
    long_position = make_position("bullish", entry=100.0, sl=98.0, tp=110.0, trade_id=1)
    short_position = make_position("bearish", entry=100.0, sl=102.0, tp=90.0, trade_id=2)

    advance(long_position, 101.0, 101.1)
    advance(short_position, 101.0, 101.1)

    assert long_position.r_multiple(101.0) > 0
    assert short_position.r_multiple(101.1) < 0
    assert long_position.trade_id != short_position.trade_id
    assert long_position.sl == 98.0 and short_position.sl == 102.0


def test_three_positions_manage_their_own_stops():
    positions = [make_position(entry=100.0, sl=97.0 + i, trade_id=i) for i in range(1, 4)]
    for position in positions:
        advance(position, 101.0, 101.1)
    assert [p.sl for p in positions] == [98.0, 99.0, 100.0]
