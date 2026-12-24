"""Deriv REST helpers: account lookup and contract purchase.

The WebSocket trading channel needs a one-time password obtained with a
Bearer token, while the REST purchase endpoint accepts the account's personal
access token directly in the body. That keeps execution to a single call.
"""
from __future__ import annotations

import asyncio
import json
import logging
import urllib.error
import urllib.request

log = logging.getLogger("mk47.deriv.rest")


class DerivRestError(RuntimeError):
    """Raised when a Deriv REST call fails."""


def _headers(settings) -> dict:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if settings.app_id:
        headers["Deriv-App-ID"] = settings.app_id
    if settings.api_token:
        headers["Authorization"] = f"Bearer {settings.api_token}"
    return headers


def _call(method: str, url: str, headers: dict, body: dict | None = None,
          timeout: float = 30.0) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise DerivRestError(f"HTTP {exc.code}: {_message(detail) or detail[:200]}") from exc
    except urllib.error.URLError as exc:
        raise DerivRestError(f"network error: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise DerivRestError("invalid JSON from Deriv") from exc


def _message(raw: str) -> str:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return raw.strip()[:200]
    errors = payload.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        return str(errors[0].get("message") or errors[0].get("code") or "")
    return ""


async def list_accounts(settings) -> list[dict]:
    """Every options account the token owns (real and demo)."""
    payload = await asyncio.to_thread(
        _call, "GET", f"{settings.rest_base}/trading/v1/options/accounts", _headers(settings)
    )
    return payload.get("data") or []


async def purchase_contract(settings, contract_parameters: dict) -> dict:
    """Buy one contract for the configured account.

    `live` trades hit the real-money endpoint; `demo` (and anything else)
    hits the demo endpoint, so a mis-set mode can never spend real money.
    """
    if not settings.execution_ready:
        raise DerivRestError(
            "DERIV_APP_ID, DERIV_API_TOKEN and DERIV_ACCOUNT_ID are required for execution"
        )
    scope = "real" if settings.trading_mode == "live" else "demo"
    body = {
        "contract_parameters": contract_parameters,
        "accounts": [{"token": settings.api_token, "account_id": settings.account_id}],
    }
    return await asyncio.to_thread(
        _call, "POST",
        f"{settings.rest_base}/trading/v1/options/contracts/bulk-purchase/{scope}",
        _headers(settings), body,
    )
