# MK47 — Gate 1 Acceptance Report

## Scope

Implemented only **Gate 1 — Data Model & Configuration Foundation** on branch `engineering/gate-1-foundation`. Replay Engine, live providers, and strategy engines were not started.

## Repository baseline

The original repository contained only `README.md` with no application source, data model, or test suite. The existing `main` branch was not modified.

## Files created

- `pyproject.toml`
- `GATE1_EXECUTION_PROMPT.md`
- `GATE1_ACCEPTANCE_REPORT.md`
- `src/mk47_foundation/__init__.py`
- `src/mk47_foundation/canonical.py`
- `src/mk47_foundation/configuration.py`
- `src/mk47_foundation/dataset.py`
- `src/mk47_foundation/events.py`
- `src/mk47_foundation/ids.py`
- `src/mk47_foundation/migrations.py`
- `src/mk47_foundation/schemas.py`
- `src/mk47_foundation/temporal.py`
- `src/mk47_foundation/trace.py`
- `tests/test_gate1.py`

## Files modified

- `README.md`

## Implemented code

- Versioned schema registry for Candle, Pivot, Swing, MSS, BOS, LiquidityEvent, DivergenceEvent, Signal, ConfirmationEvent, VirtualTrade, and PerformanceRecord.
- Schema-version rejection for unsupported versions.
- Canonical UTF-8 JSON serialization with recursive key ordering and SHA-256 hashing.
- Configuration snapshots with explicit included/excluded hash fields.
- Dataset snapshots sorted by normalized UTC candle identity, with hash computed from actual candle content and a manifest.
- UUIDv7 generation for unique runtime IDs, deterministic UUIDv5 logical event IDs, and deterministic processing keys.
- Idempotent event store and invalid Confirmation parent rejection.
- UTC temporal utilities and Pivot right-confirmation-bar lookahead protection.
- Structured Minimal Debug Trace with rule, inputs, event references, timestamps, versions, and failure reasons.
- Explicit schema compatibility/migration entrypoint; no silent semantic migration.

## Tests executed

Command:

```bash
python3 -m pytest -q
python3 -m compileall -q src
git diff --check
```

Result:

```text
8 passed in 0.04s
```

Compilation passed. `git diff --check` passed.

## Golden fixture results

| Fixture | Expected | Actual | Result |
|---|---|---|---|
| Valid Candle and required fields | Accepted | Accepted | PASS |
| Unsupported Schema Version | Rejected | Rejected | PASS |
| Missing required fields | Rejected | Rejected | PASS |
| Canonical Configuration Hash, reordered input | Same hash | Same hash | PASS |
| Changed configuration content | Different hash | Different hash | PASS |
| Dataset content hash, reordered candles | Same hash | Same hash | PASS |
| Dataset content mutation | Different hash | Different hash | PASS |
| UUID and logical identity separation | Unique runtime IDs and stable logical ID | Verified | PASS |
| Duplicate event processing | No duplicate append | Verified | PASS |
| Confirmation without parent | Rejected | Rejected | PASS |
| Pivot before right confirmation bars | Rejected | Rejected | PASS |
| Pivot at availability time | Accepted | Accepted | PASS |
| Failed Debug Trace without reason | Rejected | Rejected | PASS |
| Invalid OHLC | Rejected | Rejected | PASS |

## Initial test issue

The first test invocation reported that `pytest` was not installed in the base environment. `pytest` was installed for the test run, after which the full suite passed. The project declares its packaging metadata and test command in `pyproject.toml`; the dependency is intentionally not part of the runtime library.

## Acceptance status

**Gate 1 implementation status: PASS for the implemented foundation and listed acceptance tests.**

The repository had no pre-existing application to preserve beyond the README. This Gate does not claim that the full MK47 system is complete. It does not claim Replay, market-data connectivity, Strategy 01/02/03, MTF validation, risk execution, or live trading readiness.

## Open items

- Decide whether future production persistence should use a database rather than the current in-memory EventStore.
- Add additional schema-specific payload validation as each analysis engine is implemented.
- Add data-provider adapters and Replay Engine only in Gate 2 after explicit approval.
- Resolve any remaining market-rule decisions before strategy implementation.

## Main safety

No commit was made to `main`. All changes are on `engineering/gate-1-foundation`.
