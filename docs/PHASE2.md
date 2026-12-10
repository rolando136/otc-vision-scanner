# Phase 2 report — Chart vision foundation

Date: 2026-12-09
Version: `0.2.0-phase2`
Status: **complete and verified**

## Delivered

1. **Chart plot-area detection** (`analysis/chart_detection.py`)
   - Background estimate from a border ring, neutral-bright projection profiles
     for vertical/horizontal gridlines, saturated-pixel candle mask.
   - Preferred bounds from the outer gridlines, with a candle-extent fallback and
     a gridline-envelope fallback.
   - Structural confidence (0–0.95, never 1.0) and explicit method/notes.
2. **Candle extraction** (`analysis/candle_extraction.py`)
   - Bull/bear classification by channel dominance (not fragile hue ranges).
   - Column grouping, pitch estimation, splitting of merged groups (flagged).
   - Wick extremes, body box, open/close assignment by direction, per-candle
     purity and solidity.
   - Series quality from spacing regularity, color purity, candle count and
     split penalty; issues are surfaced rather than hidden.
3. **Estimated price calibration** (`analysis/price_calibration.py`)
   - Linear `y → price` scale from two axis values the user reads.
   - Validation of price order, pixel separation, finiteness and anchor order.
   - Reports price-per-pixel resolution; always labeled estimated.
4. **Vision pipeline** (`analysis/pipeline.py`)
   - Detection + extraction + optional calibration in one observation object.
   - Suppression when no plot is found, detection confidence < 0.30, fewer than
     3 candles, or extraction quality < 45.
   - Stale calibration is ignored when the capture size changed.
5. **Background analyzer** (`analysis/worker.py`)
   - Rate-limited (default 500 ms, 250–2000 ms) QThread consuming only the newest
     frame; no backlog, no UI stalls.
6. **UI**
   - `ui/vision_panel.py`: plot size, candle count, pitch, vision quality,
     bounds/confidence, calibration state, suppression reasons, toggles.
   - `ui/calibration_dialog.py`: manual top/bottom axis prices and anchor
     positions with validation.
   - Preview overlay: plot rectangle, detected gridlines, candle bodies/wicks.
   - Right column made scrollable to avoid clipped content.
7. **Configuration** (`AnalysisConfig`)
   - Enabled/overlay toggles, analysis interval, price anchors and the capture
     region they belong to; persisted with repair of invalid values.
8. **Tests and visual verification**
   - 28 new tests (61 total), deterministic synthetic charts with known geometry.
   - `scripts/render_phase2.py` renders the real dashboard with a synthetic frame.

## Verification evidence

- `python -m ruff check --select F,E9 .` → clean.
- `python -m pytest -q` → **61 passed**.
- Synthetic 640×400 chart, plot 560×320:
  - detection method `gridlines`, bounds within ±2 px of the drawn plot;
  - 8/8 candles extracted, geometry within ±1 px, directions correct;
  - pitch 70.0 px, regularity ≥ 0.9, quality 87/100;
  - calibration 1.0842–1.0862 → slope 6.27e-06/px;
  - priced OHLC invariants hold (`high ≥ open/close ≥ low`).
- `python scripts/render_phase2.py` produced dashboard, annotated preview and
  calibration-dialog PNGs in `%TEMP%\otc_vision_preview\`; inspected visually:
  overlay aligns with synthetic candles, panel values match the analysis.
- `python scripts/verify_ui.py` launched the real app (Phase 2 title), captured
  the 1440×900 client area and closed cleanly.
- Real capture-worker end-to-end test now also waits for a `ChartAnalysis` and
  confirms the vision panel updates.

## Bugs found and fixed during Phase 2

- Preview rejected 3-channel BGR frames; conversion now supports BGRA and BGR.
  Caught by the synthetic dashboard render.
- Candle coordinates were returned in crop space; synthetic geometry tests
  exposed a 40/20 px offset. All candle coordinates are now frame-local.
- Signal panel duplicated capture metrics and clipped the right column; the
  duplicate tiles were removed and the right column is scrollable.
- Worker teardown on double close raised `Internal C++ object already deleted`;
  shutdown is now idempotent and guarded.
- A failed analysis left the panel showing "uncalibrated" even when configured;
  error handling now preserves the calibration state.

## Known limitations (by design in Phase 2)

- Heuristics assume a dark chart with green/red candles. Blue/violet candles,
  light themes and heavy overlays can suppress analysis.
- No OCR: prices require the two visible axis labels; the mapping is estimated
  and carries the displayed pixel resolution.
- Merged candles are split by estimate and flagged; fully overlapping candles
  can still reduce quality.
- Occluded or minimized charts remain unreadable (Phase 1 limitation).
- No signal, no score, no trade action is produced in Phase 2.
- A screenshot remains an observation, not a market tick feed.

## Gate for Phase 3

Phase 2 is stable: detection and extraction are geometrically validated on
known ground truth, suppression is explicit, calibration is honest about
uncertainty, tests and the real app pass. Phase 3 may render the reconstructed
candles next to the original pixels for visual comparison.
