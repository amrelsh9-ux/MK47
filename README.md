# MK47

Intelligent Multi-Timeframe Market Analysis System.

## Current scope

This branch implements **Gate 1 — Data Model & Configuration Foundation** only. It does not implement a Replay Engine, live data integration, or strategy execution.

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

Run tests:

```bash
python3 -m pytest -q
```

Gate 2 and strategy work require explicit approval after review of the Gate 1 acceptance report.
