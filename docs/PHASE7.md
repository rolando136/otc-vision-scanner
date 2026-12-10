# Phase 7 report - signal history and snapshot outcomes

Date: 2026-12-09  
Version: `0.7.0-phase7`  
Status: **in progress**

## Safety and evidence contract

The application remains read-only. It does not click trading controls, submit
orders, use credentials, call private APIs, or fabricate chart data. Signal scores
remain technical checklist scores, not win probabilities.

A stored outcome is only an **estimated price-direction proxy**. It compares the
last visible calibrated candle close at advisory confirmation with the last
visible calibrated candle close in a later saved, usable observation captured
strictly after expiry. Resolution requires exact asset, capture-region and
calibration-context equality. Broker settlements, entry fills, payout, latency,
trade P/L and profitability are not measured.

## Delivered so far

- Local SQLite store for confirmed advisories and lifecycle states.
- Idempotent confirmation records and transitions to expired/invalidated states.
- Resolution provenance includes source observation ID and capture timestamp.
- No estimated entry price or no eligible later observation means unresolved;
  mismatched context is not guessed.
- Dashboard history card labels the outcome proxy and avoids a win-rate claim.
- `backtesting/validation.py` exposes count summaries and chronological expanding
  holdout folds over resolved records only. This is descriptive validation of a
  fixed recorded cohort, not parameter optimization or a profitability test.

## Known limitations / next work

- Walk-forward folds cannot overcome small, selected, screen-captured samples or
  determine out-of-sample trading performance. Unresolved events are excluded
  from outcome counts and explicitly counted, never assigned a result.
- Context matching is deliberately strict. A moved chart, changed calibration,
  asset switch or region mismatch leaves a signal unresolved.
- UI and persistence tests, end-to-end expiry resolution checks, remaining user
  documentation, and render verification must pass before Phase 7 can be called
  complete.
