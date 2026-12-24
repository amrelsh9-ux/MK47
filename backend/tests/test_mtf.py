"""Higher-timeframe confirmation and the target table (spec §4)."""
from app.engine import mtf
from app.engine.models import Candle, Divergence, Pivot
from app.engine.mtf import TARGET_R, best_confirmation, is_invalidated, target_for


def test_target_table_values():
    assert TARGET_R == {"none": 5.0, "M3": 6.0, "M15": 10.0,
                        "M30": 12.0, "H1": 15.0, "H4": 25.0}
    assert target_for("none") == 5.0
    assert target_for("H4") == 25.0
    assert target_for("unknown") == 5.0


def _divergence(direction, index, price):
    cur = Pivot(index=index, value=20.0, kind="low" if direction == "bullish" else "high",
                epoch=index * 60)
    ref = Pivot(index=max(0, index - 4), value=25.0, kind=cur.kind, epoch=0)
    return Divergence(kind=cur.kind, divergence_type="regular_bullish", direction=direction,
                      cur=cur, ref=ref, price_cur=price, price_ref=price + 1,
                      rsi_cur=20.0, rsi_ref=25.0, confirmed_index=index + 1)


def test_highest_timeframe_wins(monkeypatch):
    series = {"M3": [Candle(i, 1, 1, 1, 1) for i in range(10)],
              "M15": [Candle(i, 1, 1, 1, 1) for i in range(10)],
              "M30": [Candle(i, 1, 1, 1, 1) for i in range(10)],
              "H1": [Candle(i, 1, 1, 1, 1) for i in range(10)],
              "H4": [Candle(i, 1, 1, 1, 1) for i in range(10)]}

    def fake_confirms(candles, direction, **kwargs):
        if candles is series["M3"]:
            return _divergence(direction, 5, 100.0)
        if candles is series["H1"]:
            return _divergence(direction, 3, 100.0)
        return None

    monkeypatch.setattr(mtf, "timeframe_confirms", fake_confirms)
    result = best_confirmation(series, "bullish")
    assert result.timeframe == "H1"
    assert result.target_r == 15.0


def test_no_confirmation_means_base_target(monkeypatch):
    monkeypatch.setattr(mtf, "timeframe_confirms", lambda *a, **k: None)
    result = best_confirmation({"M3": [], "H1": []}, "bearish")
    assert result.timeframe == "none"
    assert result.target_r == 5.0


def test_invalidation_on_close_through_pivot():
    divergence = _divergence("bullish", 2, 100.0)  # confirmed at index 3
    candles = [Candle(i, 100, 100, 100, 100) for i in range(3)]
    candles.append(Candle(180, 100, 100, 100, 101))       # confirmation bar
    assert not is_invalidated(candles, divergence)
    candles.append(Candle(240, 100, 100, 99, 99.5))       # closes below 100
    assert is_invalidated(candles, divergence)


def test_bearish_invalidation_mirror():
    divergence = _divergence("bearish", 2, 100.0)
    candles = [Candle(i, 100, 100, 100, 100) for i in range(3)]
    candles.append(Candle(180, 100, 100, 100, 99))
    assert not is_invalidated(candles, divergence)
    candles.append(Candle(240, 100, 101, 100, 100.5))
    assert is_invalidated(candles, divergence)
