# MK47

Intelligent Multi-Timeframe Market Analysis System.

## Current scope

The `engineering/gate-1-foundation` branch implements **Gate 1 — Data Model & Configuration Foundation**. The current `engineering/gate-2-replay` branch adds the tested deterministic Replay foundation only; it does not implement live data integration or strategy execution.

Implemented foundations:

- Versioned schemas for Candle, Pivot, Swing, MSS, BOS, LiquidityEvent, DivergenceEvent, Signal, ConfirmationEvent, VirtualTrade, and PerformanceRecord.
- Canonical UTF-8 JSON and SHA-256 configuration/dataset hashing.
- UUIDv7 instance identifiers and deterministic logical event/processing keys.
- Immutable configuration snapshots and dataset manifests.
- UTC temporal validation and Pivot right-bar lookahead protection.
- Idempotent in-memory event storage with parent validation for confirmations.
- Structured Minimal Debug Trace.
- Explicit schema compatibility/migration entrypoint.
- Golden fixture tests for validation, hashing, identity, idempotency, temporal integrity, traceability, and invalid OHLC.
- Candle-by-candle deterministic replay with explicit ordering, duplicate, and missing-data policies.
- Replay step, pause, resume, reset, filtering, and no-future-candle tests.

Run tests:

```bash
python3 -m pytest -q
```

Strategy work and Gate 3 require explicit approval after review of the Gate 2 acceptance report.
