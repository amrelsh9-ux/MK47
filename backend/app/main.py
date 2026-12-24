"""HTTP API + dashboard hosting."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .broker import ExecutionError
from .config import SETTINGS
from .db import Database
from .service import TradingService

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

db = Database(SETTINGS.db_path)
service = TradingService(SETTINGS, db)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await service.start()
    try:
        yield
    finally:
        await service.stop()


app = FastAPI(title="MK47", version="1.0.0", lifespan=lifespan)


class EngineToggle(BaseModel):
    running: bool


class SettingsUpdate(BaseModel):
    fixed_balance: float | None = None
    risk_percent: float | None = None


class ExecutionTest(BaseModel):
    symbol: str = "R_100"
    direction: str = "bullish"
    stake: float = 2.0


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "source": getattr(service.feed, "source", None)}


@app.get("/api/state")
async def state() -> dict:
    return service.snapshot()


@app.post("/api/engine")
async def toggle_engine(body: EngineToggle) -> dict:
    service.set_engine_running(body.running)
    return {"running": service.engine_running}


@app.post("/api/settings")
async def update_settings(body: SettingsUpdate) -> dict:
    if body.fixed_balance is not None and body.fixed_balance <= 0:
        raise HTTPException(status_code=400, detail="fixed_balance must be positive")
    if body.risk_percent is not None and not (0 < body.risk_percent <= 100):
        raise HTTPException(status_code=400, detail="risk_percent must be 0-100")
    service.update_settings(body.fixed_balance, body.risk_percent)
    return {"fixed_balance": service.settings.fixed_balance,
            "risk_percent": service.settings.risk_percent,
            "risk_limit": service.settings.risk_limit}


@app.post("/api/execution/test")
async def execution_test(body: ExecutionTest) -> dict:
    try:
        return await service.test_execution(body.symbol, body.direction, body.stake)
    except ExecutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/trades/{trade_id}/close")
async def close_trade(trade_id: int) -> dict:
    closed = await service.close_trade(trade_id)
    if not closed:
        raise HTTPException(status_code=404, detail="trade not open")
    return {"closed": trade_id}


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="dashboard")
