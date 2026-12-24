"""Execution: paper fills, and the Deriv multiplier contract path.

Both brokers expose the same tiny interface so the engine is unaware of where
the order goes. Nothing here retries a fill blindly: a retry is only attempted
for transport errors, and the service verifies the resulting contract state
before recording a trade.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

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


class DerivBroker:
    """Live execution through the Deriv WebSocket API (multiplier contracts).

    Deriv cannot amend the stop of an open contract, so the protective stop is
    set as an amount at entry and the engine closes the contract when its own
    (breakeven / trailing) stop is reached. This path requires a funded account
    token and is intentionally not exercised by the sandbox.
    """

    name = "deriv"

    def __init__(self, client, currency: str = "USD") -> None:
        self.client = client
        self.currency = currency

    async def _contracts(self, symbol: str) -> dict:
        response = await self.client.request(
            {"contracts_for": symbol, "currency": self.currency, "product_type": "multiplier"}
        )
        available = response.get("contracts_for", {}).get("available", [])
        return {c["contract_type"]: c for c in available}

    async def open(self, request: OpenRequest) -> Fill:
        contract_type = "MULTUP" if request.direction == BULLISH else "MULTDOWN"
        contracts = await self._contracts(request.symbol)
        spec = contracts.get(contract_type)
        if spec is None:
            raise ExecutionError(f"{contract_type} unavailable for {request.symbol}")

        multiplier = _pick_multiplier(spec)
        stake = round(max(request.risk_cash, 1.0), 2)
        proposal_payload = {
            "proposal": 1,
            "symbol": request.symbol,
            "contract_type": contract_type,
            "currency": self.currency,
            "amount": stake,
            "basis": "stake",
            "multiplier": multiplier,
            "stop_loss": round(abs(request.risk_cash), 2),
            "stop_loss_type": "stake",
            "take_profit": round(abs(request.tp - request.quote.mid), 2),
            "take_profit_type": "stake",
        }
        proposal = await self._retry(lambda: self.client.request(proposal_payload))
        price = float(proposal["proposal"]["ask_price"])
        buy = await self._retry(lambda: self.client.request({
            "buy": proposal["proposal"]["id"],
            "price": price,
            "parameters": {"amount": stake, "basis": "stake", "contract_type": contract_type,
                           "currency": self.currency, "symbol": request.symbol,
                           "multiplier": multiplier},
        }))
        contract = buy.get("buy", {})
        contract_id = str(contract.get("contract_id") or "")
        if not contract_id:
            raise ExecutionError("buy did not return a contract id")
        return Fill(price=float(contract.get("buy_price") or price), lot=request.lot,
                    reference=contract_id)

    async def close(self, position, price: float) -> float:
        reference = getattr(position, "broker_ref", "") or ""
        if not reference:
            return position.unrealized(price)
        await self._retry(lambda: self.client.request({"sell": reference, "price": 0}))
        return position.unrealized(price)

    async def amend_stop(self, position, new_sl: float) -> None:
        # Deriv contracts have no amendable stop; the engine enforces it locally.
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


def _pick_multiplier(spec: dict) -> float:
    values = spec.get("multiplier_range") or spec.get("multipliers") or [100]
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return 100.0


def make_broker(settings, client=None):
    if settings.trading_mode == "live" and client is not None:
        return DerivBroker(client, settings.currency)
    return PaperBroker(settings.fixed_balance)
