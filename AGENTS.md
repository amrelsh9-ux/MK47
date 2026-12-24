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
- `DATA_SOURCE=auto` tries the Deriv WebSocket first and falls back to the
  synthetic feed when the socket cannot be opened.
- In this sandbox `ws.derivws.com` answers **HTTP 530** (egress blocked), so the
  app runs on the synthetic tape and the dashboard shows "بيانات محاكاة".
  This is expected; do not treat it as a code bug.
- The synthetic tape is accelerated: 5 ticks/second × 3 simulated seconds, i.e.
  one M1 bar every 4 seconds. That is why signals appear within seconds.

## Checks
- Unit tests (54): `docker compose -f docker-compose.base44.yml exec -T app sh -c "cd /app/backend && python -m pytest tests -q"`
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
