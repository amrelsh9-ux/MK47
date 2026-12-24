"""Synthetic market feed.

Runs the *real* engine over a reproducible random-walk tape so the dashboard,
signal engine and position manager can be exercised end to end without a Deriv
account. Prices are not Deriv quotes and nothing here places real orders.
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from typing import Awaitable, Callable

from ..engine.models import Candle, Quote
from .candles import aggregate, TF_SECONDS

log = logging.getLogger("mk47.synthetic")

# symbol, display name, base price, per-bar volatility (price units), pip size
SYMBOLS = [
    ("R_10", "Volatility 10 Index", 6350.0, 1.4, 0.01),
    ("R_25", "Volatility 25 Index", 2780.0, 1.6, 0.01),
    ("R_50", "Volatility 50 Index", 245.0, 0.42, 0.0001),
    ("R_75", "Volatility 75 Index", 98500.0, 62.0, 0.01),
    ("R_100", "Volatility 100 Index", 1580.0, 2.1, 0.01),
    ("1HZ10V", "Volatility 10 (1s) Index", 9250.0, 1.1, 0.01),
    ("1HZ25V", "Volatility 25 (1s) Index", 4210.0, 1.9, 0.01),
    ("1HZ50V", "Volatility 50 (1s) Index", 310.0, 0.36, 0.001),
    ("1HZ75V", "Volatility 75 (1s) Index", 12400.0, 8.4, 0.01),
    ("1HZ100V", "Volatility 100 (1s) Index", 760.0, 1.7, 0.01),
]

HISTORY_BARS = 24000
TICK_SECONDS = 3


class SyntheticFeed:
    source = "simulation"

    def __init__(self, settings) -> None:
        self.settings = settings
        self.assets: dict[str, dict] = {}
        self.status: dict = {"connected": True, "source": self.source, "ticks": 0}
        self.on_candle: Callable[[str, Candle], Awaitable[None]] | None = None
        self.on_quote: Callable[[Quote], Awaitable[None]] | None = None
        self._candles: dict[tuple[str, str], list[Candle]] = {}
        self._quotes: dict[str, Quote] = {}
        self._forming: dict[str, Candle] = {}
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._random = random.Random(47)
        self._now = 0
        self._tick_times: list[float] = []

    # -- interface --------------------------------------------------------
    async def start(self) -> None:
        self._seed()
        self._stop.clear()
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def candles(self, symbol: str, tf: str) -> list[Candle]:
        """Only closed candles are ever returned."""
        if tf == "M1":
            return self._candles.get((symbol, "M1"), [])
        seconds = TF_SECONDS.get(tf, 900)
        series = self._candles.get((symbol, tf), [])
        if series and series[-1].epoch + seconds > self._now:
            return series[:-1]
        return series

    async def ensure(self, symbol: str, tf: str) -> list[Candle]:
        return self.candles(symbol, tf)

    def quote(self, symbol: str) -> Quote | None:
        return self._quotes.get(symbol)

    def ticks_per_second(self) -> float:
        if len(self._tick_times) < 2:
            return 0.0
        span = self._tick_times[-1] - self._tick_times[0]
        return round(len(self._tick_times) / span, 2) if span > 0 else 0.0

    # -- generation -------------------------------------------------------
    def _seed(self) -> None:
        minute = (int(time.time()) // 60) * 60
        self._now = minute
        for index, (symbol, name, base, vol, pip) in enumerate(
                SYMBOLS[: self.settings.synthetic_symbols]):
            rng = random.Random(hash(symbol) & 0xFFFF)
            price = base
            candles: list[Candle] = []
            start = minute - HISTORY_BARS * 60
            for i in range(HISTORY_BARS):
                drift = math.sin(i / 900.0) * vol * 0.08
                o = price
                price = max(base * 0.55, price + rng.gauss(drift, vol))
                c = price
                h = max(o, c) + abs(rng.gauss(0, vol * 0.3))
                l = min(o, c) - abs(rng.gauss(0, vol * 0.3))
                candles.append(Candle(start + i * 60, o, h, l, c))
            self._candles[(symbol, "M1")] = candles
            for tf, seconds in TF_SECONDS.items():
                if tf != "M1":
                    self._candles[(symbol, tf)] = aggregate(candles, seconds)

            last = candles[-1]
            spread_factor = 0.9 + 0.25 * (index % 4)
            spread = pip * spread_factor
            self._quotes[symbol] = Quote(symbol, last.close - spread / 2,
                                         last.close + spread / 2, minute)
            self._forming[symbol] = Candle(minute, last.close, last.close,
                                           last.close, last.close)
            self.assets[symbol] = {
                "symbol": symbol,
                "display_name": name,
                "market": "synthetic_index",
                "submarket": "random_index",
                "pip_size": pip,
                "value_per_point": 1.0,
                "min_lot": 0.01,
                "max_lot": 100.0,
                "lot_step": 0.01,
                "eligible": True,
                "bar_vol": vol,
                "spread_factor": spread_factor,
            }

    async def _run(self) -> None:
        # 5 ticks/second × 3 simulated seconds => one M1 bar every 4 seconds.
        while not self._stop.is_set():
            await asyncio.sleep(0.2)
            self._now += TICK_SECONDS
            self.status["ticks"] += 1
            self._tick_times.append(time.monotonic())
            if len(self._tick_times) > 200:
                del self._tick_times[:-200]
            for symbol in list(self._quotes):
                self._advance(symbol)
            self.status["last_update"] = time.time()

    def _advance(self, symbol: str) -> None:
        quote = self._quotes[symbol]
        spec = self.assets[symbol]
        vol = max(spec["pip_size"], spec["bar_vol"] / 3.2)
        mid = max(spec["pip_size"], quote.mid + self._random.gauss(0, vol))
        spread = spec["pip_size"] * spec["spread_factor"]
        new_quote = Quote(symbol, mid - spread / 2, mid + spread / 2, self._now)
        self._quotes[symbol] = new_quote

        forming = self._forming[symbol]
        forming.high = max(forming.high, new_quote.mid)
        forming.low = min(forming.low, new_quote.mid)
        forming.close = new_quote.mid
        if new_quote.epoch >= forming.epoch + 60:
            closed = forming
            series = self._candles[(symbol, "M1")]
            series.append(closed)
            if len(series) > HISTORY_BARS:
                del series[:-HISTORY_BARS]
            self._update_higher(symbol, closed)
            self._forming[symbol] = Candle(closed.epoch + 60, closed.close, closed.close,
                                           closed.close, closed.close)
            if self.on_candle is not None:
                asyncio.create_task(self.on_candle(symbol, closed))
        if self.on_quote is not None:
            asyncio.create_task(self.on_quote(new_quote))

    def _update_higher(self, symbol: str, closed: Candle) -> None:
        for tf, seconds in TF_SECONDS.items():
            if tf == "M1":
                continue
            series = self._candles.setdefault((symbol, tf), [])
            bucket = (closed.epoch // seconds) * seconds
            if series and series[-1].epoch == bucket:
                last = series[-1]
                last.high = max(last.high, closed.high)
                last.low = min(last.low, closed.low)
                last.close = closed.close
            else:
                series.append(Candle(bucket, closed.open, closed.high, closed.low, closed.close))
                if len(series) > 1200:
                    del series[:-1200]
