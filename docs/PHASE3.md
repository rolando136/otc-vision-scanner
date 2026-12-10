# Phase 3 report — Reconstructed chart

Date: 2026-12-09
Version: `0.3.0-phase3`
Status: **complete and verified**

## Delivered

1. **Reconstruction fidelity checker** (`analysis/reconstruction.py`)
   - Paints idealized wicks and bodies from the extracted candles in the same
     plot rectangle and compares them with the source's bull/bear mask.
   - Reports per-candle and aggregate **coverage** (source pixels explained),
     **precision** (reconstruction landing on real candle pixels), IoU,
     direction agreement, spacing error and an overall fit score.
   - Independent invariants: candles ordered/non-overlapping, bodies inside
     wick ranges, spacing consistent with the estimated pitch.
   - Exposes the calibration uncertainty (± price per pixel) when calibrated.
   - Returns `None` when there is nothing to reconstruct, and never crashes the
     UI on a bad comparison.
2. **Reconstructed chart view** (`ui/chart_view.py`)
   - Draws only measured candles on a dark chart; no synthetic data.
   - Estimated price axis when calibration exists, otherwise a pixel axis.
   - Bull/bear bodies and wicks, dashed markers for merged groups split by
     estimate.
   - **Compare pixels** mode draws the source frame at reduced opacity and the
     reconstruction as bright outlines, so alignment can be inspected directly.
   - Empty state when scanning has not produced candles yet.
3. **Dashboard wiring**
   - The view updates from the same frame the analyzer used; reports are
     recomputed on every analysis and cleared when scanning stops, the region
     changes, vision is disabled, or calibration changes.
   - Header chip shows `fit NN` with a tooltip explaining that fidelity is a
     local rendering check, not a profitability estimate.
   - Compare mode is persisted (`AnalysisConfig.compare_pixels`).
4. **Tests** — 11 new (72 total), covering fidelity computation, deliberate
   invariant violations, missing pixels, overlap/edge cases, chart rendering,
   compare mode, exact frame/analysis pairing and dashboard wiring.

## How the fidelity score is computed

For the plot crop:

- `observed` = bull/bear color mask from the same thresholds used by the
  extractor.
- `reconstructed` = 1 px wick at each candle center plus its body rectangle.
- `coverage = |observed ∩ reconstructed| / |observed|`
- `precision = |observed ∩ reconstructed| / |reconstructed|`
- `fit = 100 × (0.45·coverage + 0.25·precision + 0.15·order + 0.15·spacing)`,
  capped at 99 and accepted as *usable* at ≥ 70 with ordering and containment
  intact.

**Honest limitation:** the reconstruction is built from the same extraction, so
coverage/precision measure how faithfully the *idealized drawing* explains the
source pixels and whether it overdraws. They are not an independent accuracy
measure. Ordering, containment and spacing are genuine output invariants. The
UI and docs label this as fit/fidelity, never as accuracy or win probability.

## Verification evidence

- `python -m ruff check --select F,E9 .` → clean.
- `python -m pytest -q` → **72 passed**.
- Synthetic 640×400 chart (plot 560×320, 8 candles):
  - reconstruction `fit 99/100`, coverage 100%, precision 100%,
  - direction agreement 100%, ordering/containment true,
  - calibration uncertainty ±6.27e-06 per pixel surfaced,
  - no issues.
- Deliberate failure cases:
  - reordered candle series → `order_ok` false, report unusable;
  - body moved outside the wick range → `containment_ok` false;
  - erased source candles → precision drops and an overdraw issue is listed;
  - frame that does not overlap the plot → comparison returns `None`.
- `python scripts/render_phase3.py` produced dashboard, reconstructed-chart and
  comparison PNGs in `%TEMP%\otc_vision_preview\`; inspected visually: candles
  align with the source, axis labels do not collide, compare outlines track the
  source bodies.
- `python scripts/verify_ui.py` launched the real app as
  `OTC Vision Scanner · Phase 3 · Reconstruction` and closed cleanly.

## Bugs found and fixed during Phase 3

- Containment check used the wrong sign (y grows downward), falsely rejecting
  every normal candle; caught by the first fidelity test.
- Axis caption overlapped the top price label; the "estimated/pixel axis" note
  moved into the chart legend.
- Compare mode was originally drawn as filled candles, hiding the source; it now
  uses source pixels plus bright outlines so misalignment is visible.
- A perfect synthetic fit produced a literal 100/100, which read like an
  accuracy claim; the score is capped at 99 and labeled *fit*.
- A stale frame could have been compared because analysis lags capture; the
  worker now emits the exact frame it analyzed, and the dashboard uses that
  pair. Covered by a worker-pairing regression test.
- A frame smaller than the detected bounds could slice to an empty crop; now it
  returns `None` instead of a misleading report.

## Known limitations (Phase 3)

- Fidelity is a self-consistency check, as described above; it is not external
  ground truth.
- Estimates inherit Phase 2 heuristics and the manual axis calibration.
- Fully occluded or unreadable charts still produce no reconstruction.
- No signals, scores, forecasts or trade actions are produced.

## Gate for Phase 4

Phase 3 is stable: the reconstructed chart renders only measured candles, its
fidelity report passes on known geometry, failure modes are detected and
explicit, all tests and the real app pass. Phase 4 may now build the timestamped
observation engine on top of these per-frame observations.
