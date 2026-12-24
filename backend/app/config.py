"""Runtime configuration for MK47.

Every value has a safe default so the system boots in paper mode with no
credentials. Real execution additionally requires DERIV_APP_ID,
DERIV_API_TOKEN and DERIV_ACCOUNT_ID.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

# Public market-data channel of the current Deriv API (no credentials needed).
PUBLIC_WS_ENDPOINT = "wss://api.derivws.com/trading/v1/options/ws/public"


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
    # The legacy wss://ws.derivws.com/websockets/v3 endpoint is geo-filtered
    # (Cloudflare 530/1016) from many hosting regions; the public channel below
    # streams the same market data without credentials.
    app_id: str = field(default_factory=lambda: _env("DERIV_APP_ID", ""))
    api_token: str = field(default_factory=lambda: _env("DERIV_API_TOKEN", ""))
    account_id: str = field(default_factory=lambda: _env("DERIV_ACCOUNT_ID", ""))
    ws_url: str = field(default_factory=lambda: _env("DERIV_WS_URL", ""))
    rest_base: str = field(default_factory=lambda: _env("DERIV_REST_URL", "https://api.derivws.com"))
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
    # Deriv quotes absolute spreads whose pip size varies per asset, so the
    # spread gate compares the spread with the price (basis points).
    max_spread_bps: float = field(default_factory=lambda: _num("MAX_SPREAD_BPS", 10.0))
    quarantine_seconds: int = field(default_factory=lambda: _int("SPREAD_QUARANTINE_SECONDS", 300))

    # --- Data / mode ------------------------------------------------------
    data_source: str = field(default_factory=lambda: _env("DATA_SOURCE", "auto"))  # auto|deriv|synthetic
    # paper | demo | live — demo/live place real contracts through the Deriv
    # REST purchase endpoint and require DERIV_APP_ID + DERIV_API_TOKEN +
    # DERIV_ACCOUNT_ID; without them the engine falls back to the paper broker.
    trading_mode: str = field(default_factory=lambda: _env("TRADING_MODE", "paper"))
    db_path: str = field(default_factory=lambda: _env("DB_PATH", "/data/mk47.db"))
    live_batch_size: int = field(default_factory=lambda: _int("LIVE_BATCH_SIZE", 24))
    rotation_seconds: int = field(default_factory=lambda: _int("ROTATION_SECONDS", 600))
    requests_per_second: float = field(default_factory=lambda: _num("DERIV_RPS", 4.0))
    history_bars: int = field(default_factory=lambda: _int("HISTORY_BARS", 600))
    synthetic_symbols: int = field(default_factory=lambda: _int("SYNTHETIC_SYMBOLS", 10))

    def ws_endpoint(self) -> str:
        if self.ws_url:
            return self.ws_url
        return PUBLIC_WS_ENDPOINT

    @property
    def execution_ready(self) -> bool:
        """Real execution needs an app id, a trade-scoped token and an account."""
        return bool(self.app_id and self.api_token and self.account_id)

    @property
    def risk_limit(self) -> float:
        return round(self.fixed_balance * self.risk_percent / 100.0, 8)


SETTINGS = Settings()
