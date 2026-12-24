"""Runtime configuration for MK47.

Every value has a safe default so the system boots in paper mode with no
credentials. Live trading additionally requires DERIV_API_TOKEN.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value.strip()


def _num(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(float(_env(name, str(default))))
    except ValueError:
        return default


@dataclass
class Settings:
    """Mutable runtime settings. Persisted overrides live in the DB."""

    # --- Deriv connection -------------------------------------------------
    app_id: str = field(default_factory=lambda: _env("DERIV_APP_ID", "1089"))
    api_token: str = field(default_factory=lambda: _env("DERIV_API_TOKEN", ""))
    ws_url: str = field(default_factory=lambda: _env("DERIV_WS_URL", ""))
    currency: str = field(default_factory=lambda: _env("DERIV_CURRENCY", "USD"))

    # --- Signal engine (fixed by the specification) -----------------------
    rsi_period: int = 6
    pivot_left: int = 1
    pivot_right: int = 1
    pivot_lookback: int = 4
    base_target_r: float = 5.0
    secure_r: float = 3.0
    sl_buffer_ratio: float = 0.25
    trailing_divisor: float = 3.0
    htf_context_bars: int = 6
    htf_timeframes: tuple[str, ...] = ("M3", "M15", "M30", "H1", "H4")

    # --- Risk -------------------------------------------------------------
    fixed_balance: float = field(default_factory=lambda: _num("FIXED_BALANCE", 100.0))
    risk_percent: float = field(default_factory=lambda: _num("RISK_PERCENT", 2.0))

    # --- Execution filters ------------------------------------------------
    max_spread_pips: float = field(default_factory=lambda: _num("MAX_SPREAD_PIPS", 3.0))
    quarantine_seconds: int = field(default_factory=lambda: _int("SPREAD_QUARANTINE_SECONDS", 300))

    # --- Data / mode ------------------------------------------------------
    data_source: str = field(default_factory=lambda: _env("DATA_SOURCE", "auto"))  # auto|deriv|synthetic
    trading_mode: str = field(default_factory=lambda: _env("TRADING_MODE", "paper"))  # paper|live
    db_path: str = field(default_factory=lambda: _env("DB_PATH", "/data/mk47.db"))
    live_batch_size: int = field(default_factory=lambda: _int("LIVE_BATCH_SIZE", 24))
    rotation_seconds: int = field(default_factory=lambda: _int("ROTATION_SECONDS", 600))
    requests_per_second: float = field(default_factory=lambda: _num("DERIV_RPS", 4.0))
    history_bars: int = field(default_factory=lambda: _int("HISTORY_BARS", 600))
    synthetic_symbols: int = field(default_factory=lambda: _int("SYNTHETIC_SYMBOLS", 10))

    def ws_endpoint(self) -> str:
        if self.ws_url:
            return self.ws_url
        return f"wss://ws.derivws.com/websockets/v3?app_id={self.app_id}"

    @property
    def risk_limit(self) -> float:
        return round(self.fixed_balance * self.risk_percent / 100.0, 8)


SETTINGS = Settings()
