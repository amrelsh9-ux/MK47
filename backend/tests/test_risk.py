"""Risk gate: 2% of fixed balance, lot sizing, rejection (spec §5–§7)."""
import pytest

from app.engine.models import Candle
from app.engine.risk import (
    floor_to_step, risk_limit, size_position, stop_distance, stop_price, target_price,
)


def test_risk_limit_table():
    for balance, expected in [(100, 2.0), (200, 4.0), (300, 6.0), (400, 8.0),
                              (500, 10.0), (1000, 20.0)]:
        assert risk_limit(balance, 2.0) == pytest.approx(expected)


def test_stop_price_buy_uses_low_plus_25_percent_buffer():
    candle = Candle(0, 105, 110, 100, 107)     # range 10 -> buffer 2.5
    assert stop_price("bullish", candle, 0.25) == pytest.approx(97.5)


def test_stop_price_sell_uses_high_plus_25_percent_buffer():
    candle = Candle(0, 105, 110, 100, 107)
    assert stop_price("bearish", candle, 0.25) == pytest.approx(112.5)


def test_stop_distance_is_absolute():
    assert stop_distance("bullish", 100.0, 97.5) == pytest.approx(2.5)
    assert stop_distance("bearish", 100.0, 112.5) == pytest.approx(12.5)


def test_target_price_respects_direction():
    assert target_price("bullish", 100.0, 2.0, 5.0) == pytest.approx(110.0)
    assert target_price("bearish", 100.0, 2.0, 5.0) == pytest.approx(90.0)


def test_lot_sizing_hits_the_limit():
    decision = size_position(limit=2.0, sl_distance=2.0, value_per_point=1.0,
                             min_lot=0.01, max_lot=50.0, lot_step=0.01)
    assert not decision.rejected
    assert decision.lot == pytest.approx(1.0)
    assert decision.risk_cash == pytest.approx(2.0)


def test_lot_rounds_down_never_up():
    decision = size_position(limit=2.0, sl_distance=3.0, value_per_point=1.0,
                             min_lot=0.01, max_lot=50.0, lot_step=0.01)
    assert decision.lot == pytest.approx(0.66)
    assert decision.risk_cash <= 2.0


def test_rejects_when_min_lot_risks_more_than_limit():
    decision = size_position(limit=2.0, sl_distance=400.0, value_per_point=1.0,
                             min_lot=0.01, max_lot=50.0, lot_step=0.01)
    assert decision.rejected
    assert decision.lot == 0.0
    assert "min lot" in decision.reason


def test_accepts_when_min_lot_risk_fits():
    decision = size_position(limit=2.0, sl_distance=180.0, value_per_point=1.0,
                             min_lot=0.01, max_lot=50.0, lot_step=0.01)
    assert not decision.rejected
    assert decision.lot == pytest.approx(0.01)
    assert decision.risk_cash <= 2.0


def test_point_value_scales_lot():
    decision = size_position(limit=2.0, sl_distance=1.0, value_per_point=4.0,
                             min_lot=0.01, max_lot=50.0, lot_step=0.01)
    assert decision.lot == pytest.approx(0.5)


def test_caps_at_broker_max_lot():
    decision = size_position(limit=2.0, sl_distance=0.001, value_per_point=1.0,
                             min_lot=0.01, max_lot=1.0, lot_step=0.01)
    assert decision.lot == pytest.approx(1.0)


def test_invalid_inputs_rejected():
    assert size_position(0.0, 1.0, 1.0, 0.01, 10, 0.01).rejected
    assert size_position(2.0, 0.0, 1.0, 0.01, 10, 0.01).rejected
    assert size_position(2.0, 1.0, 0.0, 0.01, 10, 0.01).rejected


def test_floor_to_step():
    assert floor_to_step(0.6666, 0.01) == pytest.approx(0.66)
    assert floor_to_step(1.0, 0.01) == pytest.approx(1.0)
