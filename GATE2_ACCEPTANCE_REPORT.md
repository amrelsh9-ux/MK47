# MK47 — Gate 2 Acceptance Report

## Scope

Implemented only **Gate 2 — Deterministic Replay** on `engineering/gate-2-replay`, branched from Gate 1 commit `98ac75c`. `main` was not modified. No strategy engine, MTF engine, live provider, risk engine, or Pull Request was created.

## Implemented

- Candle-by-candle `ReplaySession`.
- Deterministic `ReplayStep.step_id` derived from sequence and canonical candle content.
- Chronological input policy: strict rejection by default, explicit `out_of_order="sort"` for deterministic normalization.
- Duplicate candle rejection or explicit skip policy.
- Missing-candle gap marking or strict rejection.
- Asset, timeframe, and start-timestamp filters.
- Step-by-step execution with available-candle count proving no future candle is exposed.
- Pause, resume, reset, completion, and in-memory checkpoint state.
- Invalid OHLC rejection through the Gate 1 Candle validator.

## Tests

Command:

```bash
python3 -m pytest -q
python3 -m compileall -q src
git diff --check
```

Result:

```text
15 passed in 0.05s
```

The original eight Gate 1 tests passed, plus seven Gate 2 tests:

- `test_replay_is_candle_by_candle_and_step_ids_are_deterministic`
- `test_replay_pause_resume_and_reset`
- `test_replay_marks_gap_without_fabricating_a_candle`
- `test_replay_rejects_gap_when_policy_requires_complete_series`
- `test_replay_rejects_duplicates_and_out_of_order_input`
- `test_replay_filters_asset_timeframe_and_start_timestamp`
- `test_replay_processes_only_information_available_at_each_step`

## Acceptance evidence

- Same candle content in different input order produces the same step IDs when `out_of_order="sort"` is explicitly configured.
- Each step reports `available_candle_count` equal to the number of candles processed so far: 1, 2, 3.
- A missing one-minute candle is marked as `DataGap` with 60 seconds gap and no synthetic candle is inserted.
- Strict missing-data policy raises `ValueError`.
- Duplicate candles and out-of-order candles are rejected under the default strict policy.
- `pause()` preserves the cursor, `resume()` continues, and `reset()` clears results and returns the cursor to zero.
- Asset/timeframe/start-time filters are applied before replay.

## Known limitations

- Checkpoints are currently in-memory objects; durable checkpoint persistence and process restart recovery are not implemented.
- Replay produces deterministic processing steps, not analysis events from Structure/Liquidity/Divergence/Strategy engines.
- No full event-store integration is performed by Replay yet.
- Missing-candle detection uses the configured fixed timeframe interval; provider-specific session calendars and W1/MN1 boundaries are not implemented.
- `duplicate="skip"` and `invalid_ohlc="skip"` policies are configurable primitives but do not yet emit dedicated Gap/DataQuality events.
- Speed control is not implemented because this foundation is a deterministic stepping engine rather than a UI playback controller.

## Status

Gate 2 implementation is test-passing for the scope above, but the complete Replay requirements from the Master Plan remain incomplete until durable checkpoints, event integration, provider/session policies, and replay-session persistence are added.

No transition to Gate 3 was made.
