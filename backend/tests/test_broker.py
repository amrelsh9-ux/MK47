"""Execution tests: the Deriv REST broker and the new symbol payload."""
import asyncio

from app.broker import DerivRestBroker, OpenRequest, _contract_id
from app.config import Settings
from app.data.deriv_feed import DerivFeed
from app.engine.models import BULLISH, Quote


class FakeClient:
    """Stands in for the public Deriv WebSocket client."""

    def __init__(self, responses: dict) -> None:
        self.responses = responses
        self.sent: list[dict] = []

    async def request(self, payload: dict, **_: object) -> dict:
        self.sent.append(payload)
        return self.responses[next(iter(payload))]


def _settings(**overrides) -> Settings:
    settings = Settings()
    settings.trading_mode = "demo"
    settings.app_id = "12345"
    settings.api_token = "token"
    settings.account_id = "VRTC0001"
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


def test_open_buys_multiplier_with_risk_budget(monkeypatch):
    client = FakeClient({"contracts_for": {"contracts_for": {"available": [
        {"contract_type": "MULTUP", "multiplier_range": [100, 200]},
    ]}}})
    seen: dict = {}

    async def fake_purchase(settings, params):
        seen["params"] = params
        return {"data": {"transactions": [{"contract_id": 98765}]}}

    monkeypatch.setattr("app.broker.purchase_contract", fake_purchase)
    broker = DerivRestBroker(_settings(), client)
    request = OpenRequest(
        symbol="R_100", direction=BULLISH, lot=0.1, sl=99.0, tp=110.0,
        risk_cash=2.0, quote=Quote("R_100", 99.5, 100.0, 1.0),
    )

    fill = asyncio.run(broker.open(request))

    assert fill.reference == "98765"
    assert fill.price == 100.0
    assert seen["params"]["contract_type"] == "MULTUP"
    assert seen["params"]["amount"] == 2.0
    assert seen["params"]["stop_loss"] == 2.0
    # take profit is the target R expressed in stake currency
    assert seen["params"]["take_profit"] == 20.0


def test_contract_id_is_read_from_nested_transaction():
    assert _contract_id({"contract_id": "A1"}) == "A1"
    assert _contract_id({"buy": {"contract_id": 42}}) == "42"
    assert _contract_id({}) == ""


def test_assets_use_underlying_symbol_and_pip_size():
    payload = {"active_symbols": [
        {"underlying_symbol": "1HZ100V", "underlying_symbol_name": "Volatility 100 (1s)",
         "market": "synthetic_index", "pip_size": 0.01, "exchange_is_open": 1},
        {"underlying_symbol": "frxEURUSD", "underlying_symbol_name": "EUR/USD",
         "market": "forex", "pip_size": 0.0001, "exchange_is_open": 0},
        {"underlying_symbol": "BOOM500", "underlying_symbol_name": "Boom 500",
         "market": "synthetic_index", "pip_size": 0.01, "is_trading_suspended": 1},
    ]}
    feed = DerivFeed(_settings())
    feed.client = FakeClient({"active_symbols": payload})

    asyncio.run(feed._load_assets())

    assert list(feed.assets) == ["1HZ100V"]
    assert feed.assets["1HZ100V"]["display_name"] == "Volatility 100 (1s)"
    assert feed.assets["1HZ100V"]["pip_size"] == 0.01
    assert feed.client.sent == [{"active_symbols": "brief"}]


def test_execution_requires_all_credentials():
    settings = _settings()
    assert settings.execution_ready
    settings.account_id = ""
    assert not settings.execution_ready
