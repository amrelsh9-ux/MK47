"""Execution: paper fills, and real Deriv execution through the REST purchase API.

Both brokers expose the same tiny interface so the engine is unaware of where
the order goes. Nothing here retries a fill blindly: a retry is only attempted
for transport errors, and the service verifies the resulting contract state
before recording a trade.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from .deriv.rest import DerivRestError, purchase_contract
from .engine.models import BULLISH, Quote

log = logging.getLogger("mk47.broker")


class ExecutionError(RuntimeError):
    pass


@dataclass(slots=True)
class Fill:
    price: float
    lot: float
    reference: str = "paper"


@dataclass(slots=True)
class OpenRequest:
    symbol: str
    direction: str
    lot: float
    sl: float
    tp: float
    risk_cash: float
    quote: Quote


class PaperBroker:
    """Simulated fills against the live/simulated quote stream."""

    name = "paper"

    def __init__(self, starting_balance: float) -> None:
        self.starting_balance = starting_balance
        self.realized = 0.0

    @property
    def balance(self) -> float:
        return round(self.starting_balance + self.realized, 8)

    async def open(self, request: OpenRequest) -> Fill:
        price = request.quote.ask if request.direction == BULLISH else request.quote.bid
        return Fill(price=price, lot=request.lot, reference="paper")

    async def close(self, position, price: float) -> float:
        pnl = position.unrealized(price)
        self.realized += pnl
        return round(pnl, 8)

    async def amend_stop(self, position, new_sl: float) -> None:
        # Paper stops are enforced by the position manager.
        return None


class DerivRestBroker:
    """Execution on a Deriv options account through the REST purchase endpoint.

    A multiplier contract is bought with the risk budget as its stake-level
    stop, so the worst case is the same risk the engine sized. Deriv exposes no
    REST sell call, therefore the contract settles on its own stop/target while
    the engine mirrors the exit in the local trade log.
    """

    name = "deriv-rest"

    def __init__(self, settings, client=None) -> None:
        self.settings = settings
        self.client = client  # public market-data client, used for contract specs
        self.balance = settings.fixed_balance

    async def _multiplier(self, symbol: str, contract_type: str) -> float:
        if self.client is None:
            return 100.0
        response = await self.client.request({"contracts_for": symbol})
        available = response.get("contracts_for", {}).get("available", [])
        for spec in available:
            if spec.get("contract_type") == contract_type:
                return _pick_multiplier(spec)
        raise ExecutionError(f"{contract_type} unavailable for {symbol}")

    async def buy(self, symbol: str, direction: str, stake: float, quote: Quote,
                  stop_loss: float | None = None,
                  take_profit: float | None = None) -> dict:
        """Buy one multiplier contract; returns the request and Deriv's answer."""
        contract_type = "MULTUP" if direction == BULLISH else "MULTDOWN"
        multiplier = await self._multiplier(symbol, contract_type)
        params: dict = {
            "contract_type": contract_type,
            "symbol": symbol,
            "amount": round(float(stake), 2),
            "basis": "stake",
            "currency": self.settings.currency,
            "multiplier": multiplier,
        }
        if stop_loss:
            params["stop_loss"] = round(float(stop_loss), 2)
        if take_profit:
            params["take_profit"] = round(float(take_profit), 2)
        try:
            response = await purchase_contract(self.settings, params)
        except DerivRestError as exc:
            raise ExecutionError(str(exc)) from exc
        transaction = _first_transaction(response)
        if transaction.get("error"):
            raise ExecutionError(str(transaction["error"]))
        return {"contract_type": contract_type, "multiplier": multiplier,
                "transaction": transaction, "request": params}

    async def open(self, request: OpenRequest) -> Fill:
        entry = request.quote.ask if request.direction == BULLISH else request.quote.bid
        distance = abs(entry - request.sl)
        r_multiple = abs(request.tp - entry) / distance if distance > 0 else 0.0
        result = await self.buy(
            request.symbol, request.direction, request.risk_cash, request.quote,
            stop_loss=request.risk_cash,
            take_profit=request.risk_cash * r_multiple if r_multiple else None,
        )
        reference = _contract_id(result["transaction"])
        if not reference:
            raise ExecutionError(f"purchase returned no contract id: {result['transaction']}")
        return Fill(price=entry, lot=request.lot, reference=reference)

    async def close(self, position, price: float) -> float:
        # No REST sell endpoint: Deriv settles the contract on its own
        # stake-level stop/target and the engine mirrors the exit locally.
        return position.unrealized(price)

    async def amend_stop(self, position, new_sl: float) -> None:
        # A purchased contract's stop cannot be amended over REST.
        return None

    async def _retry(self, factory, attempts: int = 3):
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                return await factory()
            except ExecutionError:
                raise
            except Exception as exc:  # transport hiccup
                last = exc
                await asyncio.sleep(0.4 * (attempt + 1))
        raise ExecutionError(f"deriv request failed: {last}")


def _first_transaction(response: dict) -> dict:
    transactions = ((response.get("data") or {}).get("transactions") or [])
    return transactions[0] if transactions else {}


def _contract_id(transaction: dict) -> str:
    for key in ("contract_id", "contractId", "id"):
        value = transaction.get(key)
        if value:
            return str(value)
    for value in transaction.values():
        if isinstance(value, dict):
            found = _contract_id(value)
            if found:
                return found
    return ""


def _pick_multiplier(spec: dict) -> float:
    values = spec.get("multiplier_range") or spec.get("multipliers") or [100]
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return 100.0


def make_broker(settings, client=None):
    if settings.trading_mode in ("demo", "live") and settings.execution_ready:
        return DerivRestBroker(settings, client)
    return PaperBroker(settings.fixed_balance)
