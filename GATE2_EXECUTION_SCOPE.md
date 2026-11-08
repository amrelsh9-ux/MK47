# MK47 — Gate 2 Execution Scope

This branch is limited to Deterministic Replay. It must not implement strategies, MTF confirmation, live providers, risk management, or Gate 3.

Acceptance requires candle-by-candle processing, deterministic step identities, explicit ordering and duplicate policies, missing-data handling without fabricated candles, asset/timeframe/time filtering, step/pause/resume/reset behavior, and tests proving no future candles are exposed.

Durable checkpoints, provider-specific sessions, replay event-store integration, speed control, and live comparison remain explicitly open unless implemented and tested in this branch.
