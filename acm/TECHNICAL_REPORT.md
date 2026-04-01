# ACM Technical Report
## NSH 2026 Submission Summary

### Executive Summary
ACM is an Autonomous Constellation Manager that ingests orbital telemetry, predicts conjunctions, autonomously schedules collision-avoidance and recovery burns, and preserves constellation uptime under fuel and communication constraints.

### Criteria Mapping
#### Safety
- Critical conjunction threshold at `0.100 km`
- Autonomous evasion scheduling and execution
- Before/after miss distance and collision count exposed live
- End-of-life graveyard handling

#### Fuel Efficiency
- Tsiolkovsky-based fuel depletion
- Fleet efficiency ratio and per-satellite delta-v tracking
- Reserve-aware graveyard logic

#### Uptime
- Propagated nominal-slot comparison
- 10 km station-keeping box
- Recovery-to-slot preset and per-satellite uptime percentage

#### Algorithm Speed
- Layered conjunction pipeline
- Benchmark mode for `55 sats / 10k`, `25k`, and `50k` debris
- Live UI FPS estimate plus backend timing proof

#### UI/UX
- Cinematic mission-control dashboard
- Guided mission story and outcome band
- Non-expert explanations embedded in the interface

#### Code Quality
- Required APIs preserved
- Judge helpers are additive only
- Deterministic presets and reset flow
- Regression tests for lifecycle, presets, and frame robustness

### Why ACM Wins
- It is both visually impressive and physically defensible
- It demonstrates autonomy under blackout, not just nominal operation
- It is reproducible under judging pressure
- It gives expert judges technical proof and non-experts instant clarity
