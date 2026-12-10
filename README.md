# OTC Vision Scanner

A **read-only** desktop assistant that watches a Pocket Option OTC chart inside
Brave, measures how reliably it can see that chart, and (from later phases)
produces explainable CALL / PUT / WAIT signal cards.

> **Safety contract**
> - The app never executes trades, clicks trading buttons, or touches account credentials.
> - It only reads screen pixels that you explicitly select.
> - A confluence score is a technical checklist score, **not** a win probability.
> - No market data is invented. If a price cannot be calibrated, it will be marked estimated.
> - Not financial advice.

Current release: **v1.0.0 - Full settings and About dialog** (Phase 8 complete). 

---

## Phase status

| Phase | Scope | Status |
|---|---|---|
| 1 | PySide6 app, Brave window enumeration, region selection, capture engine, live preview, metrics | **Complete** |
| 2 | Chart boundary detection, candle extraction, price calibration | **Complete** |
| 3 | Reconstructed candle view vs. original chart | **Complete** |
| 4 | Timestamped observation engine, data-quality validation | **Complete** |
| 5 | Technical indicators, five expiration profiles, visible-candle horizons | **Complete** |
| 6 | 85/100 signal engine, hard WAIT filters, lifecycle | **Complete** |
| 7 | Signal history, snapshot outcomes, descriptive backtesting, walk-forward validation | **Complete** |
| 8 | Expanded settings dialog, About dialog | **Complete** |

Phases 2-4 add chart vision (detection, extraction, estimated calibration), a
reconstructed chart with a pixel-fidelity check, and a timestamped observation
engine that validates data quality and stores only usable frames. Phase 5 adds
indicator reads and per-expiration technical bias on top of usable frames. Phase
6 turns that evidence into an advisory `CALL` / `PUT` / `WAIT` card only when
every hard gate passes and a candidate persists across three distinct analyzed
frames. The score remains a technical checklist, never a win probability, and
nothing is executed.

---

## What works today

- **Brave aware window enumeration** on Windows (Win32) and Linux (`wmctrl`).
- **Manual chart-region selection** from a frozen desktop screenshot, plus
  "Use window bounds" for the browser client area.
- **Manual adjustment** by re-selecting the region at any time.
- **Live capture** at a configurable 10–20 FPS through `mss`.
- **Measured reality**, not assumptions:
  - actual FPS from real capture timestamps,
  - average and p95 grab latency,
  - UI frame-conversion latency,
  - frame age,
  - missed schedule slots,
  - capture state (running / paused / stale / error).
- **Live preview** of the exact pixels being read, with LIVE / STALE badges.
- **Pause / resume / stop** with clean worker shutdown.
- **Chart plot detection** from gridlines and saturated candle pixels, with an
  explicit structural-confidence score.
- **Candle extraction** (wick/body geometry, bull/bear direction) at a sampled
  2 Hz in a background worker; merged candle groups are split by estimate and
  flagged.
- **Detection overlay** on the live preview: plot rectangle, gridlines, candle
  bodies and wicks.
- **Estimated price calibration** from two axis labels you read yourself; the
  app states the pixel resolution and never claims an exact quote.
- **Vision panel** with plot size, candle count, pitch, quality, calibration
  state and suppression reasons.
- **Reconstructed chart** that redraws only the extracted candles, with an
  estimated price axis or a pixel axis.
- **Pixel-fidelity comparison**: coverage/precision against the source candle
  colors, ordering, containment and pitch invariants, plus an optional overlay
  that draws the reconstruction as outlines over the original pixels.
- **Timestamped observation engine**: each analyzed frame is converted into a
  validated snapshot with candle geometry, estimated prices when calibrated,
  quality verdict and frame metadata.
- **Data-quality validation**: explicit checks for chart detection, candle
  count, extraction quality, spacing, color purity, split groups, reconstruction
  fidelity, price calibration, capture health and suppression. Poor frames are
  never stored.
- **Duplicate suppression and continuity**: identical candle geometry is not
  stored twice; new snapshots are classified as `new`, `continuing` or `jump`.
- **Local SQLite persistence** (WAL, append-only) with a non-fatal failure path:
  if the database is unwritable, persistence disables for the session while
  capture and analysis continue.
- **Observations panel** with stored count, data-quality score, continuity, last
  frame time, session id and database path.
- **Technical analysis panel** gated by the Phase 4 usable-data verdict. It shows
  EMA, RSI, MACD, ATR, Bollinger-band and swing-structure evidence, five
  expiration-profile bias summaries, and short/medium/long visible-candle
  horizon comparisons. It is never a CALL/PUT signal or a probability.
- **Refresh screenshot** (single frame) saved as a PNG for verification.
- **Persistence** of region, FPS, asset label, expiration focus and signal gates.
- **Environment diagnostics**: capture backend, monitor count, Wayland warnings,
  actionable error messages.
- **Readiness checklist** that distinguishes "idle" from "failing".
- **Dark dashboard shell** with asset selection, MIXED/FOCUSED expiration
  selection, live preview, chart placeholder, signal card, history placeholder,
  diagnostics log and settings dialog.

---

## Install and run

Requires Python 3.12+ (tested on Python 3.14 / Windows 11).

```bash
python -m pip install -r requirements.txt
python main.py
```

On Linux, window enumeration also needs:

```bash
sudo apt install wmctrl
```

X11 is the fully supported Linux path. See [Linux and Wayland](#linux-and-wayland).

---

## Using the app (Phase 6)

1. Open the Pocket Option OTC chart in **Brave** and keep it visible.
2. Click the refresh button next to the window list.
3. Select the Brave window, then either:
   - **Use window bounds** for the browser client area, or
   - **Select region…** and drag tightly around the candle chart. The dashboard
     hides itself for that snapshot so it cannot cover the chart.
4. Press **Start scanning**. Keep the scanner window off the selected chart
   region; on Windows the app blocks start if its own window overlaps the region
   (it would otherwise capture the dashboard pixels).
5. Verify the live preview matches the chart and watch:
   - Actual FPS (should be close to the target),
   - frame age (should stay below 1 second),
   - grab/process latency,
   - missed slots.
6. **Pause** stops reading without losing the region; **Stop** ends the session.
7. Watch the **Chart vision** panel. A usable chart shows plot size, candle
   count, pitch and a vision-quality score. Suppressed analysis lists the reason
   (no chart, too few candles, irregular spacing, low confidence).
8. Optional: open **Calibrate prices…**, read the top and bottom price labels
   from the chart axis, and enter them. Candle OHLC values then carry estimated
   prices; the scale is invalidated if the capture region changes.
9. The **Reconstructed chart** redraws the measured candles. Its header shows a
   fidelity score; enable **Compare pixels** to draw the reconstruction as
   outlines over the source pixels at reduced opacity.
10. Watch the **Observations** panel. It shows the data-quality score, continuity
    (`new` / `continuing` / `jump`), the last stored frame and how many
    observations this session has written. Frames that fail the quality gate
    show `Not stored` with the reason.
11. **Store validated observations** can be switched off; analysis and the live
    preview keep running, but nothing is written.
12. Watch the **Technical analysis** panel. It appears once a frame passes the
    data-quality gate and shows EMA/RSI/MACD alignment, swing structure, the
    short/medium/long visible-candle horizons, and a bias summary for each of
    the five expirations. Each row is labelled `BULLISH`, `BEARISH` or `NEUTRAL`
    with an evidence strength; it is not a trade instruction. If a frame has
    fewer than four visible candles, the panel says so instead of guessing.
13. Watch **Signal analysis**. It remains `WAIT` while confirming across three
    distinct analyzed frames. `CALL` or `PUT` appears only when every hard gate
    passes; the card shows checklist scores, gate details, selected expiration
    and advisory countdown. Failed gates retract an active direction; signals
    expire and never execute trades.
14. **Refresh screenshot** captures one frame and saves a timestamped PNG.

The capture engine cannot read a minimized window. An occluded chart captures
whatever is on top of it; this is the honest limitation of composited desktop
capture and is reported rather than hidden.

---

## Local data

| Data | Location |
|---|---|
| Configuration (JSON) | Windows: `%LOCALAPPDATA%\\OTCVisionScanner\\config.json`; Linux: `$XDG_CONFIG_HOME/otc-vision-scanner/config.json` |
| Logs | `<app data>/logs/otc_vision_scanner.log` (rotated) |
| Single-frame snapshots | `<app data>/snapshots/chart_<timestamp>.png` |
| Validated observations (SQLite) | `<app data>/observations.sqlite3` |
| Signal history (SQLite) | `<app data>/signal_history.sqlite3` |

The observation database is append-only from the app's point of view. It stores
measured candle geometry, estimated prices (when calibrated), the quality
verdict, continuity and frame metadata. It does not store or imply market ticks,
signals or trades. A locked or unwritable database disables persistence for the
session; capture continues and the failure is surfaced in the panel.

Phase 7 signal history is stored separately from the append-only observation DB;
it contains confirmed advisory events and auditable proxy-resolution provenance.
No outcome is inferred when a usable entry or eligible later snapshot is missing.

Phase 6 enforces the signal-gate settings. Defaults: minimum confluence
**85/100**, separation **20** points, data quality **90/100**, latency **250 ms**.
All must pass, along with a sufficient technical read, healthy capture, fresh
frame, aligned expiration profile and available winning expiration, before a
candidate can confirm.

Phase 5 uses *estimated calibrated prices* when available; otherwise indicator
math uses relative pixel units and the UI says absolute price levels are
unavailable. Horizon lengths are counts of visible candles, not inferred
wall-clock timeframes. Expiration rows are sensitivity profiles, and limited
history is caveated. Technical reads remain suppressed whenever the Phase 4
data-quality gate is unusable. Phase 6 requires three distinct analyzed frames
before displaying a direction and expires the advisory after the selected
expiration. Terminal expiry/invalidation notices hold for about two seconds.
A score is a checklist, not a probability; no trade is executed.

---

## Platform notes

### Windows

- Per-monitor DPI awareness is enabled before Qt starts, so Win32, Qt and `mss`
  share physical pixel coordinates.
- `GetWindowRect` includes invisible resize borders; the app uses the client
  area for "Use window bounds" and validates every region against the virtual
  screen.
- If the scanner window overlaps the selected region, starting capture is
  blocked with an explanation; move/resize the dashboard first. The browser must
  also stay unoccluded by other windows.
- Hardware-accelerated/protected video surfaces may capture as black depending
  on the browser and GPU. Verify with the live preview.
- Do not let the display sleep or the browser minimize during a scan.

### Linux and Wayland

- `mss` uses X11/XWayland. X11 sessions are fully supported.
- On Wayland, capture may fail or only show XWayland windows; the app detects
  this and shows an actionable warning. PipeWire portal capture is **not** in
  Phase 1.
- Window enumeration requires `wmctrl`; without it, manual region selection
  still works.
- Wayland fractional scaling can make window-coordinate capture unreliable;
  prefer manual region selection in that case.

---

## Architecture (Phase 1–5 slice)

```
otc_vision_scanner/
    main.py                       entry point, logging, theme, icon
    config.py                     validated defaults and persistence model
    ui/
        dashboard.py              window, header, columns, lifecycle wiring
        capture_panel.py          Brave window/region/FPS/start-stop controls
        preview_widget.py         raw-frame preview + stale overlay
        region_selector.py        scaled desktop snapshot drag selection
        asset_selector.py         searchable OTC asset list + manual text
        expiration_selector.py    MIXED / FOCUSED expiration selection
        signal_panel.py           advisory CALL/PUT/WAIT card, hard gates
        chart_view.py             reconstructed candles + source comparison
        observation_panel.py      quality verdict, stored count, continuity, DB path
        technical_panel.py        indicator read, expiration profiles, horizons
        vision_panel.py           chart-vision diagnostics, overlay toggle
        calibration_dialog.py     manual axis-price anchors
        settings.py               score / quality / latency gate dialog
        log_view.py               Qt logging bridge and diagnostics panel
        theme.py, widgets.py      dark theme, cards, chips, logo
    vision/
        window_detection.py       Win32/wmctrl enumeration, Brave detection, DPI
        screen_capture.py         mss worker, probe, metrics, snapshots, QImage
    analysis/
        chart_detection.py        plot bounds from gridlines/candle pixels
        candle_extraction.py      candle groups, wick/body geometry, quality
        price_calibration.py      linear pixel-to-price mapping (estimated)
        pipeline.py               detection + extraction + calibration result
        reconstruction.py         idealization fidelity vs. source pixels
        quality.py                weighted data-quality gate for each frame
        observations.py           observation model, signature, tracker
        indicators.py             aligned SMA/EMA/RSI/ATR/BB/MACD/structure math
        technical.py              technical snapshots, horizons, expiration profiles
        worker.py                 rate-limited background analyzer
    data/
        observations.py           append-only SQLite observation store
    utils/
        configuration.py          atomic JSON store and app paths
        validation.py             region/clamping helpers
        logging.py                console + rotating file logging
    tests/                        128 automated tests
    scripts/                      Phase render and launch verification helpers
```

`backtesting/` remains a documented placeholder for later phases.

---

## Tests and verification

```bash
python -m pytest -q
```

Phase 6 suite adds:

- weighted confluence scoring, strict quality/capture/freshness/latency/score/
  separation/agreement/expiration gates, and RSI stretch handling;
- lifecycle coverage for three distinct-frame confirmation, duplicate-frame
  protection, expiry, gate invalidation, opposing reads and focused expirations;
- signal-card gate/readiness rendering, WAIT during confirmation, and reset;
- dashboard lifecycle wiring. The same deterministic phase-6 chart render checks
  `CONFIRMING CALL 1/3` -> `CONFIRMED CALL` and saves screenshots.

Phase 5 suite adds:

- aligned indicator math with explicit `None` warm-up (SMA, EMA, RSI, ATR,
  Bollinger bands, MACD, linear/normalized slope, swing structure, momentum);
- technical snapshots: minimum four visible candles, five expiration profiles,
  bounded strengths, and explicit visible-candle horizon counts;
- calibrated-price vs. relative-pixel adapters, and no read for suppressed or
  too-short charts;
- technical-panel rendering, reset-to-waiting behavior and absence of
  CALL/PUT wording in technical rows and tooltips;
- dashboard wiring that populates technical analysis only from usable frames.

Phase 4 suite adds:

- data-quality gate on good frames, blank frames, missing fidelity reports,
  uncalibrated frames and unhealthy capture statistics;
- observation construction with estimated prices, JSON-serializable records and
  uncalibrated pixel-only snapshots;
- duplicate suppression, continuity classification (`new`, `continuing`,
  `jump`) and candle-count deltas;
- SQLite initialization, schema versioning, save/count/recent round-trip,
  duplicate ids, bad paths, newer schemas and reopen;
- observation-panel rendering, storage toggle and reset behavior;
- dashboard end-to-end storage: usable frame stored once, identical frame
  suppressed, poor frame not written, storage toggle persisted and enforced.

Phase 3 suite adds:

- fidelity report on a synthetic chart: full coverage/precision, matched
  direction, ordering and containment invariants;
- calibration uncertainty exposure and missing/overdrawn pixel detection;
- deliberate invariant violations (reordered series, body outside wick range);
- frames that do not overlap the detected plot;
- reconstructed-chart rendering, compare-mode outlines, clear-state behavior,
  worker frame pairing and end-to-end dashboard wiring.

Phase 2 suite adds:

- chart detection on synthetic gridline charts, candle-extent fallback and
  blank-frame rejection;
- candle geometry against known synthetic wick/body coordinates, doji handling,
  touching-candle splitting and empty-plot reporting;
- linear calibration math, invalid/inverted anchor rejection and stale-size
  invalidation;
- full pipeline: priced OHLC invariant checks, BGRA acceptance, suppression on
  blank frames and bad input;
- vision panel state, overlay rendering and calibration-dialog validation.

Phase 1 suite covers:

- configuration defaults, clamping, corrupt-file recovery, atomic writes;
- FPS meter, rolling latency statistics, BGRA→BGR conversion;
- region validation against the virtual screen;
- real `mss` probe and one-shot frame capture;
- capture-worker streaming, pause, stop and real timestamps;
- Brave window detection and safe enumeration;
- dashboard construction, persistence, focus selection and settings;
- scaled region-selector → physical pixel mapping;
- overlap detection between the scanner window and the chart region;
- end-to-end dashboard capture (frames reach the preview, stats update, stop works).

Visual checks:

```bash
python scripts/render_dashboard.py   # saves dashboard + settings PNGs to temp
python scripts/render_phase2.py      # synthetic chart + overlay + calibration PNGs
python scripts/render_phase3.py      # reconstructed chart + pixel-comparison PNGs
python scripts/render_phase4.py      # observation panel + stored-observation PNGs
python scripts/render_phase5.py      # technical panel + five expiration-profile PNGs
python scripts/render_phase6.py      # checks confirmation lifecycle + signal/dashboard PNGs
python scripts/verify_ui.py          # launches the real app, screenshots it, closes it
```

On the development machine (Windows 11, 1920×1080, Python 3.14.8):
**128 tests passed**; live capture measured at ~15 FPS with grab latency in the
low single-digit milliseconds and no missed slots. On a synthetic 560×320 plot the
pipeline detected the gridline bounds, extracted all 8 candles, calibrated
1.0842–1.0862, scored vision quality 87/100 and reconstruction fit 99/100 with
100% idealized coverage/precision. That frame produced a data-quality score of
85/100 and was stored once in SQLite as a `new` observation; an identical frame
was suppressed as a duplicate.

The Phase 5 render feeds an 18-candle synthetic uptrend (drawing primitives, not
market data). It reports 18 visible candles from estimated prices, data quality
98/100, aligned-bullish expiration profiles and a 60s profile explicitly marked
short-history-limited. The Phase 6 render feeds the same synthetic chart across
three distinct analyzed frames: it displays `WAIT / CONFIRMING CALL 1/3`, then
confirms a 90/100 bullish checklist (0/100 bearish), with all hard gates passed
and a 60-second advisory duration. These are software fixtures, not market data,
backtests or performance results. See [docs/PHASE6.md](docs/PHASE6.md).

---

## Explicit limitations / non-claims

- A screenshot is a **visual observation**, not a tick feed. It is never treated
  as a guaranteed market data record.
- Phase 2 chart vision is heuristic: it assumes a dark chart with green/red
  candles and visible gridlines or candle pixels. Blue/violet candles, light
  themes, overlays and heavy occlusion can lower quality or suppress analysis.
- Price calibration is manual and estimated from two visible axis labels; there
  is no OCR. Every price derived from it inherits the pixel resolution shown in
  the dialog and panel.
- Candle extraction reports merged groups and splits them by estimate; touching
  candles can reduce quality and are flagged, never silently invented.
- Reconstruction fidelity is a **local rendering check**, not an independent
  ground truth: the idealized candles are built from the same extraction. It
  proves the drawing is consistent with visible pixels and flags overdraw,
  ordering and containment failures; it does not prove the extraction is
  correct against an outside reference.
- An observation is a **validated screenshot snapshot**, not a market tick. It
  inherits the vision heuristics, manual price calibration and frame timing.
  Duplicate suppression is geometric and intentionally conservative; a changed
  chart that happens to keep identical candle shapes can be treated as a
  duplicate.
- Data quality is a visibility/measurement score, not a probability of a correct
  trade. The reconstruction gate requires a source frame; frames that cannot be
  compared are not stored.
- Phase 5 technical reads are evidence summaries. Phase 6 scores are weighted
  checklists with no validated predictive claim; neither is a win probability.
  Displayed CALL/PUT labels are advisory only, never forecasts or executions.
- Expiration profiles are sensitivity weightings over visible candles. They do
  not establish the chart's real candle duration or the outcome of a trade.
- The example 85/100 threshold is a technical confluence gate, not a 85% chance
  of winning.
- At a 90% net payout the break-even win rate is 52.63%; payout, entry delay and
  execution uncertainty must all be modeled before any profitability claim.
- No browser automation, private APIs, cookies, DOM access or credentials.

## Phase 7: signal history and snapshot outcomes (in progress)

Confirmed advisories are recorded locally in `signal_history.sqlite3`. A result is
resolved only when a later **saved, usable, calibrated** chart observation is
captured strictly after advisory expiry and asset, capture region, and calibration
anchors match exactly. The comparison is between estimated visible-candle closes;
it is a price-direction proxy, not a broker settlement, trade P/L, or proof of an
edge. Events without a usable estimated entry, or without an eligible later
observation, remain unresolved. History can be disabled by storage failures without
stopping capture or analysis.

The `backtesting/validation.py` helpers currently provide descriptive summaries
and chronological expanding-window holdout folds over **resolved recorded proxy
outcomes only**. They do not fabricate candles, infer missing outcomes, simulate
fills, optimize parameters, or establish profitability. Phase 7 remains in
progress while this storage and analysis surface is tested and documented.
