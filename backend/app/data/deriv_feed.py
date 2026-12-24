"""Live Deriv market data: asset discovery, tick streams, M1 candles, HTF history.

Deriv charges a request budget, so M1 streaming rotates through the eligible
symbol set in batches while every symbol is still discovered and evaluated.
Symbols with an open position are pinned so trailing never loses its feed.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable

from ..deriv.client import DerivClient, DerivError
from ..engine.models import Candle, Quote
from .candles import aggregate, TF_SECONDS

log = logging.getLogger("mk47.derivfeed")


class DerivFeed:
    source = "deriv"

    def __init__(self, settings) -> None:
        self.settings = settings
        self.client = DerivClient(settings.ws_endpoint(), settings.api_token,
                                  settings.requests_per_second)
        self.assets: dict[str, dict] = {}
        self.status: dict = {"connected": False, "source": self.source, "ticks": 0}
        self.on_candle: Callable[[str, Candle], Awaitable[None]] | None = None
        self.on_quote: Callable[[Quote], Awaitable[None]] | None = None
        self.pinned: set[str] = set()
        self._candles: dict[tuple[str, str], list[Candle]] = {}
        self._htf: dict[tuple[str, str], tuple[float, list[Candle]]] = {}
        self._quotes: dict[str, Quote] = {}
        self._forming: dict[str, Candle] = {}
        self._subscribed: set[str] = set()
        self._rotation = 0
        self._stop = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self._tick_times: list[float] = []

    # -- interface --------------------------------------------------------
    async def start(self) -> None:
        await self.client.connect()
        self.status["connected"] = True
        await self._load_assets()
        await self._subscribe_batch(initial=True)
        self._tasks.append(asyncio.create_task(self._rotate_loop()))
        self._tasks.append(asyncio.create_task(self._supervise()))

    async def stop(self) -> None:
        self._stop.set()
        for task in self._tasks:
            task.cancel()
        await self.client.close()

    def candles(self, symbol: str, tf: str) -> list[Candle]:
        if tf == "M1":
            return self._candles.get((symbol, "M1"), [])
        cached = self._htf.get((symbol, tf))
        return cached[1] if cached else []

    async def ensure(self, symbol: str, tf: str) -> list[Candle]:
        if tf == "M1":
            return self.candles(symbol, "M1")
        key = (symbol, tf)
        cached = self._htf.get(key)
        now = time.time()
        ttl = TF_SECONDS.get(tf, 900) * 0.5
        if cached and now - cached[0] < ttl:
            return cached[1]
        try:
            response = await self.client.request({
                "ticks_history": symbol,
                "style": "candles",
                "granularity": TF_SECONDS[tf],
                "count": 300,
                "end": "latest",
            })
            candles = [_candle(row) for row in response.get("candles", [])]
        except Exception as exc:
            log.warning("htf history failed for %s %s: %s", symbol, tf, exc)
            m1 = self.candles(symbol, "M1")
            candles = aggregate(m1, TF_SECONDS[tf]) if m1 else []
        # Only fully closed higher-timeframe candles may drive a decision.
        cutoff = int(time.time())
        candles = [c for c in candles if c.epoch + TF_SECONDS[tf] <= cutoff]
        if candles:
            self._htf[key] = (now, candles)
        return candles

    def quote(self, symbol: str) -> Quote | None:
        return self._quotes.get(symbol)

    # -- discovery --------------------------------------------------------
    async def _load_assets(self) -> None:
        response = await self.client.request({"active_symbols": "brief"})
        for item in response.get("active_symbols", []):
            if not int(item.get("exchange_is_open", 1)) or int(item.get("is_trading_suspended", 0)):
                continue
            # The current API lists the tradable id as `underlying_symbol`
            # (older payloads used `symbol`); ticks/history accept either.
            symbol = item.get("symbol") or item.get("underlying_symbol")
            if not symbol:
                continue
            self.assets[symbol] = {
                "symbol": symbol,
                "display_name": item.get("display_name") or item.get("underlying_symbol_name", symbol),
                "market": item.get("market", ""),
                "submarket": item.get("submarket", ""),
                "pip_size": float(item.get("pip_size") or item.get("pip") or 0.01),
                "value_per_point": 1.0,
                "min_lot": 0.01,
                "max_lot": 100.0,
                "lot_step": 0.01,
                "eligible": True,
            }
        log.info("discovered %d deriv symbols", len(self.assets))

    def pool(self) -> list[str]:
        return [s for s in self.assets if self.assets[s].get("eligible")]

    # -- streaming --------------------------------------------------------
    async def _subscribe_batch(self, initial: bool = False) -> None:
        size = max(1, self.settings.live_batch_size)
        symbols = self.pool()
        if not symbols:
            return
        start = (self._rotation * size) % len(symbols)
        batch = symbols[start:start + size]
        if len(batch) < size:
            batch += symbols[: size - len(batch)]
        if initial:
            pinned = sorted(self.pinned)
            batch = list(dict.fromkeys(batch + pinned))
        for symbol in batch:
            if symbol in self._subscribed:
                continue
            try:
                await self._subscribe(symbol)
            except Exception as exc:
                log.warning("subscribe %s failed: %s", symbol, exc)

    async def _subscribe(self, symbol: str) -> None:
        self._subscribed.add(symbol)

        def handler(message: dict) -> None:
            self._on_tick(symbol, message)

        await self.client.request({"ticks": symbol, "subscribe": 1}, stream_handler=handler)
        try:
            history = await self.client.request({
                "ticks_history": symbol,
                "style": "candles",
                "granularity": 60,
                "count": self.settings.history_bars,
                "end": "latest",
            })
            candles = [_candle(row) for row in history.get("candles", [])]
            bucket = (int(time.time()) // 60) * 60
            candles = [c for c in candles if c.epoch < bucket]
            if candles:
                self._candles[(symbol, "M1")] = candles
                self._forming[symbol] = Candle(
                    bucket, candles[-1].close, candles[-1].close,
                    candles[-1].close, candles[-1].close,
                )
        except Exception as exc:
            log.warning("history %s failed: %s", symbol, exc)

    def _on_tick(self, symbol: str, message: dict) -> None:
        tick = message.get("tick")
        if not tick:
            return
        quote = Quote(symbol, float(tick["bid"]), float(tick["ask"]), float(tick["epoch"]))
        self._quotes[symbol] = quote
        self.status["ticks"] = int(self.status.get("ticks", 0)) + 1
        self.status["last_update"] = time.time()
        now = time.monotonic()
        self._tick_times.append(now)
        if len(self._tick_times) > 200:
            del self._tick_times[:-200]

        bucket = (int(quote.epoch) // 60) * 60
        forming = self._forming.get(symbol)
        if forming is None or forming.epoch != bucket:
            if forming is not None:
                self._store_closed(symbol, forming)
            self._forming[symbol] = Candle(bucket, quote.mid, quote.mid, quote.mid, quote.mid)
        else:
            forming.high = max(forming.high, quote.mid)
            forming.low = min(forming.low, quote.mid)
            forming.close = quote.mid

        if self.on_quote is not None:
            asyncio.create_task(self.on_quote(quote))

    def _store_closed(self, symbol: str, candle: Candle) -> None:
        series = self._candles.setdefault((symbol, "M1"), [])
        if series and series[-1].epoch == candle.epoch:
            series[-1] = candle
        else:
            series.append(candle)
        if len(series) > 6000:
            del series[:-6000]
        if self.on_candle is not None:
            asyncio.create_task(self.on_candle(symbol, candle))

    def ticks_per_second(self) -> float:
        if len(self._tick_times) < 2:
            return 0.0
        span = self._tick_times[-1] - self._tick_times[0]
        return round(len(self._tick_times) / span, 2) if span > 0 else 0.0

    async def _rotate_loop(self) -> None:
        while not self._stop.is_set():
            await asyncio.sleep(max(60, self.settings.rotation_seconds))
            self._rotation += 1
            try:
                await self.client.request({"forget_all": "ticks"})
            except DerivError as exc:
                log.debug("forget_all failed: %s", exc)
            self._subscribed.clear()
            self._forming.clear()
            await self._subscribe_batch()

    async def _supervise(self) -> None:
        while not self._stop.is_set():
            await asyncio.sleep(5)
            if not self.client.connected:
                log.warning("deriv disconnected, reconnecting")
                self.status["connected"] = False
                try:
                    await self.client.connect()
                    self.status["connected"] = True
                    self._subscribed.clear()
                    await self._subscribe_batch(initial=True)
                except Exception as exc:
                    log.warning("reconnect failed: %s", exc)


def _candle(row: dict) -> Candle:
    return Candle(int(row["epoch"]), float(row["open"]), float(row["high"]),
                  float(row["low"]), float(row["close"]))
