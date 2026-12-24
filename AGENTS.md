# AGENTS.md — MK47

Non-obvious facts about running this repo in the Base44 sandbox.

## Stack
- Single Python service (`backend/app`) serving both the JSON API and the static
  dashboard (`frontend/`) on port 3000 via uvicorn `--reload`.
- No build step, no node. Dependencies come from `backend/requirements.txt`,
  installed by the compose command at container start (pip cache lives in the
  `mk47_pip` volume).
- SQLite database at `/data/mk47.db` (volume `mk47_data`), WAL mode.

## Data source
- Real Deriv market data comes from the public channel
  `wss://api.derivws.com/trading/v1/options/ws/public` (no credentials), the
  default of `Settings.ws_endpoint()`. Override with `DERIV_WS_URL`.
- The legacy `wss://ws.derivws.com/websockets/v3` endpoint is **geo-filtered**
  from this sandbox: the WebSocket handshake answers Cloudflare **530 / error
  code 1016** and `api.deriv.com` answers **1010**, while TLS and DNS resolve
  fine. That is an egress restriction, not a code bug — do not try to work
  around it, use the public channel above.
- `active_symbols` on the current API returns `underlying_symbol` (no
  `symbol`) and `pip_size`; the feed uses those, and ticks/history accept the
  same id. `product_type`, `landing_company` and `currency` are rejected as
  unknown fields on this channel, and `authorize` is not available there.
- `docker-compose.base44.yml` sets `DATA_SOURCE=deriv` so a feed failure is
  loud; set `DATA_SOURCE=auto` to allow the synthetic fallback again.
- The synthetic tape is accelerated: 5 ticks/second × 3 simulated seconds, i.e.
  one M1 bar every 4 seconds. That is why signals appear within seconds.

## Execution (demo / real)
- `TRADING_MODE=demo` (compose default) places multiplier contracts through the
  REST endpoint `POST /trading/v1/options/contracts/bulk-purchase/demo`; `live`
  uses the `/real` sibling. Both need `DERIV_APP_ID` (a **registered**
  application id — `1089` is rejected with "Invalid application"),
  `DERIV_API_TOKEN` (a PAT with the `trade` scope) and `DERIV_ACCOUNT_ID`.
  Without all three the service logs a warning and stays on the paper broker.
- Quick check: `curl -s -X POST localhost:3000/api/execution/test -H
  'Content-Type: application/json' -d '{"symbol":"R_100","direction":"bullish","stake":2}'`
  (also a button on the dashboard).
- Deriv exposes no REST sell call, so a purchased contract settles on its own
  stake-level stop/target while the engine mirrors the exit in the local trade
  log; `close_reason`/`pnl` there are the engine's own book, not the account's.
- The spread gate is relative (`MAX_SPREAD_BPS`, default 10 bps of price)
  because Deriv's synthetic indices quote absolute spreads with unrelated pip
  sizes — a pip-based cap rejects every real asset.

## Checks
- Unit tests (58): `docker compose -f docker-compose.base44.yml exec -T app sh -c "cd /app/backend && python -m pytest tests -q"`
- Backtest: `... python -m tools.backtest --symbol R_100 --bars 4000 --seed 11`
- API smoke: `curl -s localhost:3000/api/state`

## Gotchas
- The signal engine only evaluates **closed** candles. Both feeds filter the
  forming higher-timeframe candle before confirming, otherwise the HTF check
  would look ahead.
- `Database.execute` accepts a dict for named placeholders — passing a dict to a
  positional query silently binds column names as values (that bug produced
  column-name rows once; do not reintroduce it).
- A signal id is claimed in the DB *before* the order is sent, which is what
  makes execution idempotent across reconnects and restarts.
- Multiple positions per symbol are intentional (spec §10). Identical entries
  from one confirmation candle are separate signals against different reference
  pivots, not duplicates.
