"""SQLite persistence layer (WAL, single writer lock)."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any, Iterable

from .engine.models import Candle, Pivot

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS assets (
    symbol TEXT PRIMARY KEY,
    display_name TEXT,
    market TEXT,
    submarket TEXT,
    pip_size REAL DEFAULT 0,
    value_per_point REAL DEFAULT 1,
    min_lot REAL DEFAULT 0,
    max_lot REAL DEFAULT 0,
    lot_step REAL DEFAULT 0,
    eligible INTEGER DEFAULT 0,
    quarantined_until REAL DEFAULT 0,
    quarantine_reason TEXT,
    last_spread REAL DEFAULT 0,
    last_price REAL DEFAULT 0,
    updated_at REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS candles (
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    open REAL, high REAL, low REAL, close REAL,
    PRIMARY KEY (symbol, tf, epoch)
);

CREATE TABLE IF NOT EXISTS pivots (
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,
    kind TEXT NOT NULL,
    idx INTEGER NOT NULL,
    epoch INTEGER NOT NULL,
    price REAL,
    rsi REAL,
    confirmed_epoch INTEGER,
    PRIMARY KEY (symbol, tf, kind, epoch)
);

CREATE TABLE IF NOT EXISTS signals (
    id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    direction TEXT NOT NULL,
    divergence_type TEXT NOT NULL,
    cur_pivot_epoch INTEGER,
    ref_pivot_epoch INTEGER,
    price_cur REAL, price_ref REAL,
    rsi_cur REAL, rsi_ref REAL,
    confirmation_epoch INTEGER,
    htf TEXT DEFAULT 'none',
    target_r REAL DEFAULT 5,
    status TEXT DEFAULT 'detected',
    reason TEXT,
    created_at REAL
);
CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_at DESC);

CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id TEXT,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    divergence_type TEXT,
    entry_price REAL,
    lot REAL,
    risk_cash REAL,
    sl REAL,
    tp REAL,
    initial_sl REAL,
    initial_sl_distance REAL,
    target_r REAL,
    htf TEXT,
    value_per_point REAL,
    secured INTEGER DEFAULT 0,
    trailing INTEGER DEFAULT 0,
    trailing_distance REAL DEFAULT 0,
    status TEXT DEFAULT 'open',
    close_reason TEXT,
    exit_price REAL,
    pnl REAL,
    broker_ref TEXT,
    opened_at REAL,
    closed_at REAL
);
CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status, opened_at DESC);

CREATE TABLE IF NOT EXISTS sl_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_id INTEGER,
    ts REAL,
    old_sl REAL,
    new_sl REAL,
    reason TEXT
);

CREATE TABLE IF NOT EXISTS errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    source TEXT,
    message TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class Database:
    def __init__(self, path: str) -> None:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # -- primitives -------------------------------------------------------
    def execute(self, sql: str, params: Iterable[Any] | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.conn.execute(sql, params if isinstance(params, dict) else tuple(params))
            self.conn.commit()
            return cur

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]

    def _update(self, table: str, key_col: str, key: Any, values: dict) -> None:
        if not values:
            return
        cols = ", ".join(f"{k}=?" for k in values)
        self.execute(f"UPDATE {table} SET {cols} WHERE {key_col}=?", [*values.values(), key])

    # -- settings ---------------------------------------------------------
    def get_setting(self, key: str) -> str | None:
        rows = self.query("SELECT value FROM settings WHERE key=?", (key,))
        return rows[0]["value"] if rows else None

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )

    # -- assets -----------------------------------------------------------
    def upsert_asset(self, asset: dict) -> None:
        cols = ["symbol", "display_name", "market", "submarket", "pip_size",
                "value_per_point", "min_lot", "max_lot", "lot_step", "eligible",
                "quarantined_until", "quarantine_reason", "last_spread",
                "last_price", "updated_at"]
        values = [asset.get(c) for c in cols]
        placeholders = ",".join("?" for _ in cols)
        updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != "symbol")
        self.execute(
            f"INSERT INTO assets({','.join(cols)}) VALUES({placeholders}) "
            f"ON CONFLICT(symbol) DO UPDATE SET {updates}",
            values,
        )

    def list_assets(self) -> list[dict]:
        return self.query("SELECT * FROM assets ORDER BY symbol")

    def get_asset(self, symbol: str) -> dict | None:
        rows = self.query("SELECT * FROM assets WHERE symbol=?", (symbol,))
        return rows[0] if rows else None

    # -- candles / pivots -------------------------------------------------
    def save_candles(self, symbol: str, tf: str, candles: Iterable[Candle]) -> None:
        rows = [(symbol, tf, c.epoch, c.open, c.high, c.low, c.close) for c in candles]
        if not rows:
            return
        with self._lock:
            self.conn.executemany(
                "INSERT INTO candles(symbol,tf,epoch,open,high,low,close) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(symbol,tf,epoch) DO UPDATE SET open=excluded.open,"
                "high=excluded.high,low=excluded.low,close=excluded.close",
                rows,
            )
            self.conn.commit()

    def load_candles(self, symbol: str, tf: str, limit: int = 600) -> list[Candle]:
        rows = self.query(
            "SELECT epoch,open,high,low,close FROM candles WHERE symbol=? AND tf=? "
            "ORDER BY epoch DESC LIMIT ?",
            (symbol, tf, limit),
        )
        return [Candle(r["epoch"], r["open"], r["high"], r["low"], r["close"]) for r in reversed(rows)]

    def save_pivots(self, symbol: str, tf: str, pivots: Iterable[Pivot]) -> None:
        rows = [(symbol, tf, p.kind, p.index, p.epoch, p.value, p.value, p.epoch)
                for p in pivots]
        if not rows:
            return
        with self._lock:
            self.conn.executemany(
                "INSERT INTO pivots(symbol,tf,kind,idx,epoch,price,rsi,confirmed_epoch) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(symbol,tf,kind,epoch) DO NOTHING",
                rows,
            )
            self.conn.commit()

    # -- signals ----------------------------------------------------------
    def insert_signal(self, signal: dict) -> bool:
        try:
            self.execute(
                "INSERT INTO signals(id,symbol,timeframe,direction,divergence_type,"
                "cur_pivot_epoch,ref_pivot_epoch,price_cur,price_ref,rsi_cur,rsi_ref,"
                "confirmation_epoch,htf,target_r,status,reason,created_at) "
                "VALUES(:id,:symbol,:timeframe,:direction,:divergence_type,"
                ":cur_pivot_epoch,:ref_pivot_epoch,:price_cur,:price_ref,:rsi_cur,:rsi_ref,"
                ":confirmation_epoch,:htf,:target_r,:status,:reason,:created_at)",
                signal,
            )
            return True
        except sqlite3.IntegrityError:
            return False

    def update_signal(self, signal_id: str, values: dict) -> None:
        self._update("signals", "id", signal_id, values)

    def recent_signals(self, limit: int = 60) -> list[dict]:
        return self.query("SELECT * FROM signals ORDER BY created_at DESC LIMIT ?", (limit,))

    def signal_exists(self, signal_id: str) -> bool:
        return bool(self.query("SELECT 1 FROM signals WHERE id=?", (signal_id,)))

    # -- trades -----------------------------------------------------------
    def insert_trade(self, trade: dict) -> int:
        cols = ["signal_id", "symbol", "direction", "divergence_type", "entry_price",
                "lot", "risk_cash", "sl", "tp", "initial_sl", "initial_sl_distance",
                "target_r", "htf", "value_per_point", "secured", "trailing",
                "trailing_distance", "status", "broker_ref", "opened_at"]
        values = [trade.get(c) for c in cols]
        cur = self.execute(
            f"INSERT INTO trades({','.join(cols)}) VALUES({','.join('?' for _ in cols)})",
            values,
        )
        return int(cur.lastrowid)

    def update_trade(self, trade_id: int, values: dict) -> None:
        self._update("trades", "id", trade_id, values)

    def open_trades(self) -> list[dict]:
        return self.query("SELECT * FROM trades WHERE status='open' ORDER BY opened_at")

    def recent_trades(self, limit: int = 40) -> list[dict]:
        return self.query("SELECT * FROM trades ORDER BY opened_at DESC LIMIT ?", (limit,))

    def trade_stats(self) -> dict:
        row = self.query(
            "SELECT COUNT(*) AS n, COALESCE(SUM(pnl),0) AS pnl, "
            "COALESCE(SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END),0) AS wins "
            "FROM trades WHERE status='closed'"
        )[0]
        return {"closed": row["n"], "pnl": row["pnl"], "wins": row["wins"]}

    def log_sl_event(self, trade_id: int, old_sl: float, new_sl: float, reason: str) -> None:
        self.execute(
            "INSERT INTO sl_events(trade_id,ts,old_sl,new_sl,reason) VALUES(?,?,?,?,?)",
            (trade_id, time.time(), old_sl, new_sl, reason),
        )

    def log_error(self, source: str, message: str) -> None:
        self.execute(
            "INSERT INTO errors(ts,source,message) VALUES(?,?,?)",
            (time.time(), source, str(message)[:800]),
        )

    def recent_errors(self, limit: int = 20) -> list[dict]:
        return self.query("SELECT * FROM errors ORDER BY ts DESC LIMIT ?", (limit,))

    def prune_candles(self, symbol: str, tf: str, keep: int = 900) -> None:
        self.execute(
            "DELETE FROM candles WHERE symbol=? AND tf=? AND epoch < "
            "(SELECT MIN(epoch) FROM (SELECT epoch FROM candles WHERE symbol=? AND tf=? "
            "ORDER BY epoch DESC LIMIT ?))",
            (symbol, tf, symbol, tf, keep),
        )
