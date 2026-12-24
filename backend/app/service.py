"""Trading service: wires the data feed, signal engine, risk gate and executor."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from .broker import DerivRestBroker, ExecutionError, OpenRequest, PaperBroker, make_broker
from .config import Settings
from .db import Database
from .engine import divergence as div_engine
from .engine.models import BEARISH, BULLISH, Candle, Divergence, Position, Signal
from .engine.mtf import best_confirmation
from .engine.pivots import find_pivots
from .engine.positions import advance, build_position, describe
from .engine.risk import risk_limit, size_position, stop_price
from .engine.rsi import rsi_series

log = logging.getLogger("mk47.service")


class TradingService:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.feed = None
        self.broker = PaperBroker(settings.fixed_balance)
        self.positions: dict[int, Position] = {}
        self.quarantine: dict[str, dict] = {}
        self.engine_running = True
        self.started_at = 0.0
        self.last_scan = 0.0
        self.last_error = ""
        self._locks: dict[str, asyncio.Lock] = {}
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._signals_today = 0

    # -- lifecycle --------------------------------------------------------
    async def start(self) -> None:
        self._load_overrides()
        self.started_at = time.time()
        self.broker = PaperBroker(self.settings.fixed_balance)
        self._restore_positions()
        self.feed = await self._make_feed()
        self.feed.on_candle = self._on_candle
        self.feed.on_quote = self._on_quote
        await self.feed.start()
        self.broker = self._make_broker()
        self._tasks.append(asyncio.create_task(self._housekeeping()))
        log.info("service started on %s feed with %s broker", self.feed.source, self.broker.name)

    async def stop(self) -> None:
        self._stop.set()
        for task in self._tasks:
            task.cancel()
        if self.feed is not None:
            await self.feed.stop()

    async def _make_feed(self):
        mode = self.settings.data_source
        if mode in ("auto", "deriv"):
            from .data.deriv_feed import DerivFeed
            feed = DerivFeed(self.settings)
            try:
                await asyncio.wait_for(feed.start(), timeout=25)
                return feed
            except Exception as exc:
                self.db.log_error("deriv", f"live feed unavailable: {exc}")
                if mode == "deriv":
                    raise
                log.warning("falling back to synthetic feed: %s", exc)
        from .data.synthetic import SyntheticFeed
        return SyntheticFeed(self.settings)

    def _make_broker(self):
        broker = make_broker(self.settings, getattr(self.feed, "client", None))
        if isinstance(broker, PaperBroker):
            # Realised P/L of the paper book is fully derivable from the log.
            broker.realized = float(self.db.trade_stats()["pnl"])
            if self.settings.trading_mode in ("demo", "live"):
                log.warning("execution requested but credentials are incomplete; "
                            "falling back to the paper broker")
        else:
            log.info("execution broker %s on account %s",
                     broker.name, self.settings.account_id)
        return broker

    async def test_execution(self, symbol: str, direction: str, stake: float) -> dict:
        """Buy one small contract on the configured Deriv account.

        This is the deliberate end-to-end execution check: it proves the app
        id, token and account id authenticate and that a contract is accepted.
        """
        if not isinstance(self.broker, DerivRestBroker):
            raise ExecutionError(
                "تنفيذ Deriv غير مهيأ: أضف DERIV_APP_ID و DERIV_API_TOKEN و DERIV_ACCOUNT_ID"
            )
        if direction not in (BULLISH, BEARISH):
            raise ExecutionError(f"unknown direction: {direction}")
        quote = self.feed.quote(symbol) if self.feed is not None else None
        if quote is None:
            raise ExecutionError(f"no live quote for {symbol}")
        stake = round(max(1.0, float(stake)), 2)
        result = await self.broker.buy(
            symbol, direction, stake, quote,
            stop_loss=round(stake * 0.5, 2), take_profit=stake,
        )
        return {
            "mode": self.settings.trading_mode,
            "account": self.settings.account_id,
            "symbol": symbol,
            "contract_type": result["contract_type"],
            "multiplier": result["multiplier"],
            "request": result["request"],
            "transaction": result["transaction"],
        }

    def _load_overrides(self) -> None:
        try:
            balance = self.db.get_setting("fixed_balance")
            if balance is not None:
                self.settings.fixed_balance = float(balance)
            percent = self.db.get_setting("risk_percent")
            if percent is not None:
                self.settings.risk_percent = float(percent)
            running = self.db.get_setting("engine_running")
            if running is not None:
                self.engine_running = bool(running)
        except Exception as exc:
            log.warning("could not load settings: %s", exc)

    def _restore_positions(self) -> None:
        for row in self.db.open_trades():
            try:
                position = build_position(row)
                self.positions[position.trade_id] = position
                if self.feed is not None:
                    self.feed.pinned.add(position.symbol)
            except Exception as exc:
                self.db.log_error("restore", f"trade {row.get('id')}: {exc}")

    # -- market callbacks -------------------------------------------------
    async def _on_candle(self, symbol: str, candle: Candle) -> None:
        self.last_scan = time.time()
        if not self.engine_running:
            return
        lock = self._locks.setdefault(symbol, asyncio.Lock())
        if lock.locked():
            return
        async with lock:
            try:
                await self._scan(symbol)
            except Exception as exc:
                log.exception("scan failed for %s", symbol)
                self.last_error = str(exc)
                self.db.log_error("scan", f"{symbol}: {exc}")

    async def _scan(self, symbol: str) -> None:
        series = self.feed.candles(symbol, "M1")
        if len(series) < self.settings.rsi_period + 6:
            return
        candles = series[-self.settings.history_bars:]
        closes = [c.close for c in candles]
        rsi = rsi_series(closes, self.settings.rsi_period)
        divergences = div_engine.detect_divergences(
            candles, rsi, lookback=self.settings.pivot_lookback,
            left=self.settings.pivot_left, right=self.settings.pivot_right,
        )
        last_index = len(candles) - 1
        fresh = div_engine.divergences_confirmed_at(divergences, last_index)
        if not fresh:
            return

        epochs = [c.epoch for c in candles]
        pivots = find_pivots(rsi, epochs, self.settings.pivot_left, self.settings.pivot_right)
        self.db.save_pivots(symbol, "M1", pivots[-40:])
        for divergence in fresh:
            await self._handle_signal(symbol, divergence, candles[last_index])

    async def _handle_signal(self, symbol: str, divergence: Divergence,
                             confirmation_candle: Candle) -> None:
        signal_id = Signal.make_id(symbol, "M1", divergence.divergence_type,
                                   divergence.cur.epoch, divergence.ref.epoch)
        if self.db.signal_exists(signal_id):
            return

        series = {}
        for timeframe in self.settings.htf_timeframes:
            series[timeframe] = await self.feed.ensure(symbol, timeframe)
        confirmation = best_confirmation(
            series, divergence.direction,
            rsi_period=self.settings.rsi_period,
            lookback=self.settings.pivot_lookback,
            context_bars=self.settings.htf_context_bars,
        )

        asset = self.feed.assets.get(symbol)
        quote = self.feed.quote(symbol)
        limit = risk_limit(self.settings.fixed_balance, self.settings.risk_percent)

        record: dict[str, Any] = {
            "id": signal_id,
            "symbol": symbol,
            "timeframe": "M1",
            "direction": divergence.direction,
            "divergence_type": divergence.divergence_type,
            "cur_pivot_epoch": divergence.cur.epoch,
            "ref_pivot_epoch": divergence.ref.epoch,
            "price_cur": divergence.price_cur,
            "price_ref": divergence.price_ref,
            "rsi_cur": round(divergence.rsi_cur, 3),
            "rsi_ref": round(divergence.rsi_ref, 3),
            "confirmation_epoch": confirmation_candle.epoch,
            "htf": confirmation.timeframe,
            "target_r": confirmation.target_r,
            "created_at": time.time(),
            "status": "rejected",
            "reason": "",
        }

        reason = self._gate(symbol, asset, quote)
        if reason:
            record["reason"] = reason
            self.db.insert_signal(record)
            return

        entry = quote.ask if divergence.direction == BULLISH else quote.bid
        sl = stop_price(divergence.direction, confirmation_candle, self.settings.sl_buffer_ratio)
        distance = abs(entry - sl)
        if distance <= 0:
            record["reason"] = "invalid stop distance"
            self.db.insert_signal(record)
            return

        decision = size_position(
            limit, distance, float(asset["value_per_point"]),
            float(asset["min_lot"]), float(asset["max_lot"]), float(asset["lot_step"]),
        )
        if decision.rejected:
            record["reason"] = decision.reason
            self.db.insert_signal(record)
            return

        tp = entry + distance * confirmation.target_r * (1 if divergence.direction == BULLISH else -1)

        # Claim the signal id first: this is what makes execution idempotent.
        record["status"] = "executed"
        record["reason"] = "opened"
        if not self.db.insert_signal(record):
            return

        try:
            fill = await self.broker.open(OpenRequest(
                symbol=symbol, direction=divergence.direction, lot=decision.lot,
                sl=sl, tp=tp, risk_cash=decision.risk_cash, quote=quote,
            ))
        except ExecutionError as exc:
            self.db.update_signal(signal_id, {"status": "rejected",
                                              "reason": f"execution rejected: {exc}"})
            self.db.log_error("execution", f"{symbol}: {exc}")
            return

        entry = fill.price
        distance = abs(entry - sl)
        tp = entry + distance * confirmation.target_r * (1 if divergence.direction == BULLISH else -1)

        trade = {
            "signal_id": signal_id,
            "symbol": symbol,
            "direction": divergence.direction,
            "divergence_type": divergence.divergence_type,
            "entry_price": entry,
            "lot": decision.lot,
            "risk_cash": round(decision.lot * distance * float(asset["value_per_point"]), 8),
            "sl": sl,
            "tp": tp,
            "initial_sl": sl,
            "initial_sl_distance": distance,
            "target_r": confirmation.target_r,
            "htf": confirmation.timeframe,
            "value_per_point": float(asset["value_per_point"]),
            "secured": 0,
            "trailing": 0,
            "trailing_distance": 0.0,
            "status": "open",
            "broker_ref": fill.reference,
            "opened_at": time.time(),
        }
        trade_id = self.db.insert_trade(trade)
        trade["id"] = trade_id
        self.positions[trade_id] = build_position(trade)
        if hasattr(self.feed, "pinned"):
            self.feed.pinned.add(symbol)

        self._signals_today += 1

    def _gate(self, symbol: str, asset: dict | None, quote) -> str:
        if asset is None:
            return "unknown asset"
        if getattr(self.broker, "balance", 1) <= 0:
            return "insufficient balance"
        entry = self.quarantine.get(symbol)
        if entry and entry["until"] > time.time():
            return f"asset quarantined: {entry['reason']}"
        if quote is None:
            return "no live quote"
        # Deriv quotes absolute spreads whose pip size varies per asset, so the
        # gate compares the spread with the price instead of a pip count.
        price = quote.mid
        if price > 0:
            spread_bps = quote.spread / price * 10_000
            if spread_bps > self.settings.max_spread_bps:
                self.quarantine[symbol] = {
                    "until": time.time() + self.settings.quarantine_seconds,
                    "reason": f"spread {spread_bps:.1f} bps",
                }
                return f"spread too wide ({spread_bps:.1f} bps)"
        return ""

    # -- position management ----------------------------------------------
    async def _on_quote(self, quote) -> None:
        for position in list(self.positions.values()):
            if position.symbol != quote.symbol:
                continue
            events = advance(
                position, quote.bid, quote.ask,
                secure_r=self.settings.secure_r,
                trailing_divisor=self.settings.trailing_divisor,
            )
            for event in events:
                if event.kind == "sl":
                    self.db.update_trade(position.trade_id, {
                        "sl": event.price,
                        "secured": int(position.secured),
                        "trailing": int(position.trailing),
                        "trailing_distance": position.trailing_distance,
                    })
                    self.db.log_sl_event(position.trade_id, position.initial_sl,
                                         event.price, event.reason)
                    await self.broker.amend_stop(position, event.price)
                elif event.kind == "close":
                    await self._close(position, event.price, event.reason)

    async def _close(self, position: Position, price: float, reason: str) -> None:
        pnl = await self.broker.close(position, price)
        self.db.update_trade(position.trade_id, {
            "status": "closed",
            "exit_price": price,
            "pnl": round(pnl, 8),
            "close_reason": reason,
            "closed_at": time.time(),
            "sl": position.sl,
        })
        self.positions.pop(position.trade_id, None)
        if hasattr(self.feed, "pinned") and not any(
                p.symbol == position.symbol for p in self.positions.values()):
            self.feed.pinned.discard(position.symbol)

    async def close_trade(self, trade_id: int) -> bool:
        position = self.positions.get(trade_id)
        if position is None:
            return False
        quote = self.feed.quote(position.symbol)
        if quote is None:
            return False
        price = quote.bid if position.direction == BULLISH else quote.ask
        await self._close(position, price, "manual")
        return True

    # -- settings / snapshot ----------------------------------------------
    def set_engine_running(self, running: bool) -> None:
        self.engine_running = bool(running)
        self.db.set_setting("engine_running", self.engine_running)

    def update_settings(self, fixed_balance: float | None, risk_percent: float | None) -> None:
        if fixed_balance is not None:
            self.settings.fixed_balance = float(fixed_balance)
            self.db.set_setting("fixed_balance", self.settings.fixed_balance)
            if isinstance(self.broker, PaperBroker):
                self.broker.starting_balance = self.settings.fixed_balance
        if risk_percent is not None:
            self.settings.risk_percent = float(risk_percent)
            self.db.set_setting("risk_percent", self.settings.risk_percent)

    async def _housekeeping(self) -> None:
        while not self._stop.is_set():
            await asyncio.sleep(15)
            try:
                for position in self.positions.values():
                    self.db.update_trade(position.trade_id, {
                        "sl": position.sl,
                        "secured": int(position.secured),
                        "trailing": int(position.trailing),
                        "trailing_distance": position.trailing_distance,
                    })
                if isinstance(self.broker, PaperBroker):
                    # Realised P/L is fully derivable from closed trades, so the
                    # paper balance can never drift from the trade log.
                    self.broker.realized = float(self.db.trade_stats()["pnl"])
                self._persist_assets()
            except Exception as exc:
                log.warning("housekeeping: %s", exc)

    def _persist_assets(self) -> None:
        if self.feed is None:
            return
        now = time.time()
        for symbol, asset in self.feed.assets.items():
            quote = self.feed.quote(symbol)
            entry = self.quarantine.get(symbol)
            self.db.upsert_asset({
                **asset,
                "eligible": int(bool(asset.get("eligible", True))),
                "quarantined_until": entry["until"] if entry else 0,
                "quarantine_reason": entry["reason"] if entry else None,
                "last_spread": quote.spread if quote else 0,
                "last_price": quote.mid if quote else 0,
                "updated_at": now,
            })

    def snapshot(self) -> dict:
        now = time.time()
        positions = [describe(p) for p in self.positions.values()]
        unrealized = sum(p["pnl"] for p in positions)
        balance = getattr(self.broker, "balance", self.settings.fixed_balance)
        assets = []
        if self.feed is not None:
            for symbol, asset in self.feed.assets.items():
                quote = self.feed.quote(symbol)
                entry = self.quarantine.get(symbol)
                assets.append({
                    "symbol": symbol,
                    "name": asset.get("display_name", symbol),
                    "market": asset.get("market", ""),
                    "pip_size": asset.get("pip_size"),
                    "price": round(quote.mid, 5) if quote else None,
                    "spread_bps": round(quote.spread / quote.mid * 10_000, 1)
                    if quote and quote.mid else None,
                    "quarantined": bool(entry and entry["until"] > now),
                    "eligible": bool(asset.get("eligible", True)),
                })
        assets.sort(key=lambda a: a["symbol"])
        active = len(getattr(self.feed, "_subscribed", {}) or {}) or len(assets)
        stats = self.db.trade_stats()
        return {
            "system": {
                "running": self.engine_running,
                "source": getattr(self.feed, "source", "unknown"),
                "mode": self.settings.trading_mode,
                "connected": bool(getattr(self.feed, "status", {}).get("connected")),
                "uptime": int(now - self.started_at) if self.started_at else 0,
                "last_scan": self.last_scan,
                "tick_rate": getattr(self.feed, "ticks_per_second", lambda: 0)(),
                "assets_discovered": len(assets),
                "assets_active": active,
                "assets_quarantined": sum(1 for a in assets if a["quarantined"]),
                "assets_ineligible": sum(1 for a in assets if not a["eligible"]),
                "last_error": self.last_error,
            },
            "execution": {
                "mode": self.settings.trading_mode,
                "broker": getattr(self.broker, "name", "paper"),
                "account": self.settings.account_id,
                "ready": isinstance(self.broker, DerivRestBroker),
            },
            "capital": {
                "fixed_balance": self.settings.fixed_balance,
                "risk_percent": self.settings.risk_percent,
                "risk_limit": risk_limit(self.settings.fixed_balance, self.settings.risk_percent),
                "balance": round(balance, 2),
                "equity": round(balance + unrealized, 2),
                "open_positions": len(positions),
                "open_risk": round(sum(p["risk"] for p in positions), 2),
                "unrealized": round(unrealized, 2),
                "realized": round(stats["pnl"], 2),
                "closed": stats["closed"],
                "wins": stats["wins"],
            },
            "positions": positions,
            "signals": self.db.recent_signals(40),
            "trades": self.db.recent_trades(30),
            "assets": assets,
            "errors": self.db.recent_errors(8),
            "server_time": now,
        }
