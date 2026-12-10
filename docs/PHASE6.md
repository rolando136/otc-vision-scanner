# Phase 6 report - Confluence signals and hard WAIT gates

Date: 2026-12-09  
Version: `0.6.0-phase6`  
Status: **complete and verified**

## Scope and safety

Phase 6 converts the Phase 5 technical snapshot into an advisory `CALL`, `PUT`
or `WAIT` assessment. It is deliberately read-only: it does not click trading
controls, submit orders, access account credentials or use private APIs. The
confluence score is a technical checklist score, not a win probability or a
claim of profitability. No market data is fabricated.

A directional label appears only after every hard gate passes and the same
candidate persists across three distinct analyzed frames. `WAIT` remains visible
while the candidate is confirming.

## Delivered

1. **Signal engine** (`analysis/signals.py`)
   - Seven checklist groups sum to 100: expiration profiles (30), visible-candle
     horizons (20), EMA (10), MACD (10), RSI (10), swing structure (10), and
     slope (10).
   - RSI credit is withheld for stretched readings (bullish at/above 78,
     bearish at/below 22). Indicator inputs that are unavailable do not earn
     credit.
   - Hard gates require a sufficient technical read, usable data quality at
     the configured threshold, healthy running capture, a fresh frame, bounded
     capture-plus-analysis latency, minimum confluence, minimum side
     separation, expiration-profile agreement matching the leading side, and
     an eligible selected expiration.
   - MIXED mode considers all configured expirations. FOCUSED mode only
     considers the selected expiration; no unselected profile can win the
     advisory duration.
2. **Lifecycle**
   - Three distinct analyzed frames are required to confirm. Re-evaluating the
     same frame does not advance the candidate counter.
   - A confirmed advisory holds for its chosen expiration in seconds.
   - A failed gate immediately retracts a live assessment and holds an
     invalidation label briefly. An opposing read retracts the active direction
     and starts confirmation for the other side immediately. Expiry holds its
     terminal label briefly before a new candidate may form.
   - Asset, expiration focus, signal settings and chart resets clear the
     lifecycle state.
3. **Signal card** (`ui/signal_panel.py`)
   - Shows WAIT during confirmation and direction only for confirmed signals.
   - Displays bullish/bearish checklist scores, data quality, expiration
     agreement, selected duration/countdown, each hard gate, and capture
     readiness separately.
   - Repeats the read-only and non-probability disclaimers.
4. **Dashboard wiring** (`ui/dashboard.py`)
   - Evaluates analyzed frames and updates expiry/readiness on UI ticks.
   - Uses analyzed frame identifiers to prevent duplicate-frame confirmation.
   - Clears the signal state when the chart or relevant settings are reset.
5. **Verification artifacts**
   - `scripts/render_phase6.py` feeds three analyzed synthetic drawing frames
     through the dashboard, verifies the CONFIRMING-to-CONFIRMED progression,
     and writes confirming, confirmed and dashboard PNGs under
     `%TEMP%\\otc_vision_preview`.

## Honesty constraints

- A checklist score is not a probability, success rate or recommendation.
- Prices are estimated only when calibration is valid; otherwise the technical
  adapter uses relative pixel units.
- Horizons count visible candles, not wall-clock periods. The visible history
  may be shorter than an expiration's nominal duration and is identified as
  limited where applicable.
- Signals are advisory and expire according to the selected duration. They do
  not execute, track outcomes or validate an edge.
- Capture/readiness fixtures used by tests and rendering are synthetic software
  fixtures, never live or invented market data.

## Tests and verification

Phase 6 adds 13 tests:

- `tests/test_signals.py` (10): checklist and strict filters, quality/capture/
  freshness/latency gates, distinct-frame confirmation, expiry, invalidation,
  opposing reads, selected expiration and idle state.
- `tests/test_signal_panel.py` (3): confirmation and gate/readiness rendering,
  reset behavior, and dashboard lifecycle wiring.

Full suite: **128 passed** (`python -m pytest -q`). Targeted Ruff on all Phase 6
engine, UI and test files: **clean**. The wider repository still has
pre-existing diagnostics outside this phase's scope.

```bash
python scripts/render_phase6.py  # checks CONFIRMING -> CONFIRMED and saves PNGs
python scripts/verify_ui.py      # launches and closes the real dashboard
```

Render result (18-candle synthetic rising chart, drawing primitives - not market
data): quality 98/100, aligned bullish profiles, 90/100 bullish checklist,
0/100 bearish checklist, all hard gates passed, and a confirmed CALL advisory
with a 60-second duration. The confirming render showed `WAIT` and
`CONFIRMING CALL 1/3`. This is a deterministic UI/engine integration fixture,
not a backtest or market-performance result.

Outputs: `%TEMP%\\otc_vision_preview\\dashboard_phase6.png`,
`signal_panel_confirming_phase6.png`, and `signal_panel_phase6.png`.

## Known limitations

- This phase does not store signal history, observe expiry outcomes, backtest,
  or estimate predictive performance; those belong to Phase 7 and remain
  unimplemented.
- Checklist parameters and indicator settings remain fixed/configuration
  thresholds remain manually adjustable; the complete settings surface and
  packaging are Phase 8 work.
- The score is a hand-weighted confluence checklist with no validated predictive
  claims. It must not be interpreted as a win rate or edge.

## Next

Phase 7 (signal history, snapshot-based outcome proxies, descriptive backtesting
and walk-forward validation) is **in progress** under `docs/PHASE7.md`. Its
outcomes are estimated visible-snapshot price-direction comparisons, not broker
settlements or profitability claims.
