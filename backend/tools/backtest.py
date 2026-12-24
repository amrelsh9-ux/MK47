"""Walk-forward backtest of the exact signal + position engines.

    python -m tools.backtest --symbol R_100 --bars 6000 --seed 7
    python -m tools.backtest --csv data/R_100.csv --pip 0.01

Candles come from a CSV (epoch,open,high,low,close) or from the same synthetic
walk the demo feed uses. Signals are detected on closed bars only and filled at
the next bar's open, so there is no look-ahead in the entry.
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data.candles import aggregate  # noqa: E402
from app.engine.divergence import detect_divergences, divergences_confirmed_at  # noqa: E402
from app.engine.models import BULLISH, Candle, Position  # noqa: E402
from app.engine.mtf import best_confirmation  # noqa: E402
from app.engine.positions import advance  # noqa: E402
from app.engine.risk import risk_limit, size_position, stop_price  # noqa: E402
from app.engine.rsi import rsi_series  # noqa: E402

HTF = ("M3", "M15", "M30", "H1", "H4")
TF_SECONDS = {"M3": 180, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400}
WINDOW = 600
WARMUP = 200


def synthetic_candles(bars: int, seed: int, base: float = 1000.0, vol: float = 1.6) -> list[Candle]:
    rng = random.Random(seed)
    price = base
    out: list[Candle] = []
    for i in range(bars):
        drift = math.sin(i / 900.0) * vol * 0.08
        o = price
        price = max(base * 0.5, price + rng.gauss(drift, vol))
        c = price
        h = max(o, c) + abs(rng.gauss(0, vol * 0.3))
        l = min(o, c) - abs(rng.gauss(0, vol * 0.3))
        out.append(Candle(i * 60, o, h, l, c))
    return out


def load_csv(path: str) -> list[Candle]:
    rows: list[Candle] = []
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            rows.append(Candle(int(float(row["epoch"])), float(row["open"]),
                               float(row["high"]), float(row["low"]), float(row["close"])))
    return rows


def run(candles: list[Candle], pip: float, balance: float, risk_percent: float,
        max_spread_pips: float = 3.0) -> dict:
    spread = pip * 1.2
    limit = risk_limit(balance, risk_percent)
    open_positions: list[Position] = []
    pending: list[dict] = []
    closed: list[dict] = []
    rejected = 0
    next_id = 1

    for i in range(WARMUP, len(candles)):
        bar = candles[i]

        for order in pending:
            direction = order["direction"]
            entry = bar.open + (spread / 2 if direction == BULLISH else -spread / 2)
            distance = abs(entry - order["sl"])
            if distance <= 0:
                rejected += 1
                continue
            decision = size_position(limit, distance, 1.0, 0.01, 100.0, 0.01)
            if decision.rejected:
                rejected += 1
                continue
            tp = entry + distance * order["target_r"] * (1 if direction == BULLISH else -1)
            open_positions.append(Position(
                trade_id=next_id, signal_id=order["signal_id"], symbol="BT",
                direction=direction, entry_price=entry, lot=decision.lot,
                risk_cash=decision.risk_cash, sl=order["sl"], tp=tp,
                initial_sl=order["sl"], initial_sl_distance=distance,
                value_per_point=1.0, target_r=order["target_r"], htf=order["htf"],
                divergence_type=order["divergence_type"], opened_at=bar.epoch,
            ))
            next_id += 1
        pending.clear()

        # Only the adverse extreme and the close are used: intrabar order is
        # unknown, so trails are never tightened off a favourable spike.
        for position in list(open_positions):
            extreme = bar.low if position.direction == BULLISH else bar.high
            for price in (extreme, bar.close):
                events = advance(position, price - spread / 2, price + spread / 2)
                if any(e.kind == "close" for e in events):
                    break
            for event in events:
                if event.kind == "close":
                    pnl = position.unrealized(event.price)
                    closed.append({"pnl": pnl, "risk": position.risk_cash,
                                   "reason": event.reason, "r": pnl / position.risk_cash
                                   if position.risk_cash else 0.0})
                    open_positions.remove(position)
                    break

        window = candles[max(0, i - WINDOW + 1): i + 1]
        if len(window) < 60:
            continue
        rsi = rsi_series([c.close for c in window], 6)
        divergences = detect_divergences(window, rsi, lookback=4)
        fresh = divergences_confirmed_at(divergences, len(window) - 1)
        if not fresh:
            continue

        series = {tf: aggregate(window, seconds) for tf, seconds in TF_SECONDS.items()}
        for divergence in fresh:
            confirmation = best_confirmation(series, divergence.direction, context_bars=6)
            sl = stop_price(divergence.direction, bar, 0.25)
            pending.append({
                "signal_id": f"{divergence.divergence_type}-{divergence.cur.epoch}",
                "direction": divergence.direction,
                "divergence_type": divergence.divergence_type,
                "sl": sl, "target_r": confirmation.target_r, "htf": confirmation.timeframe,
            })

    wins = [t for t in closed if t["pnl"] > 0]
    r_values = [t["r"] for t in closed]
    equity = 0.0
    peak = 0.0
    drawdown = 0.0
    for value in r_values:
        equity += value
        peak = max(peak, equity)
        drawdown = min(drawdown, equity - peak)

    return {
        "bars": len(candles),
        "trades": len(closed),
        "wins": len(wins),
        "win_rate": round(100 * len(wins) / len(closed), 1) if closed else 0.0,
        "rejected": rejected,
        "net_r": round(sum(r_values), 2),
        "avg_r": round(statistics.fmean(r_values), 3) if r_values else 0.0,
        "max_drawdown_r": round(drawdown, 2),
        "by_reason": {reason: sum(1 for t in closed if t["reason"] == reason)
                      for reason in {t["reason"] for t in closed}},
        "open_at_end": len(open_positions),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="MK47 walk-forward backtest")
    parser.add_argument("--symbol", default="SYNTH")
    parser.add_argument("--bars", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--vol", type=float, default=1.6)
    parser.add_argument("--pip", type=float, default=0.01)
    parser.add_argument("--csv", default=None)
    parser.add_argument("--balance", type=float, default=100.0)
    parser.add_argument("--risk", type=float, default=2.0)
    args = parser.parse_args()

    candles = load_csv(args.csv) if args.csv else synthetic_candles(args.bars, args.seed, vol=args.vol)
    result = run(candles, args.pip, args.balance, args.risk)
    print(f"backtest {args.symbol} · {result['bars']} bars")
    if not args.csv:
        print("  NOTE: synthetic tape — a random-entry control scores just as high, "
              "so these numbers prove the plumbing, not an edge. Use --csv for real data.")
    for key, value in result.items():
        if key != "bars":
            print(f"  {key:>16}: {value}")


if __name__ == "__main__":
    main()
