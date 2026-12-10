# Phase 4 report — Timestamped observation engine

Date: 2026-12-09
Version: `0.4.0-phase4`
Status: **complete and verified**

## Delivered

1. **Data-quality validation** (`analysis/quality.py`)
   - One explicit `DataQuality` verdict per analyzed frame: weighted
     **0–100 score**, level (`good` / `degraded` / `poor`) and the ordered list
     of failed reasons.
   - Ten named checks: chart detected, enough candles, extraction quality,
     regular spacing, color purity, no split groups, reconstruction fit,
     price-axis state, capture health and analysis-active (not suppressed).
   - Hard **usable gate** (all must hold): analysis not suppressed, detection
     confidence ≥ 0.30, ≥ 3 candles, extraction quality ≥ 45/100, a usable
     reconstruction report, healthy capture, and score ≥ 60.
   - `good` requires a usable frame **and** score ≥ 80; an unusable frame that
     still scores ≥ 60 is reported as `degraded`; otherwise `poor`.
   - This is a visibility/measurement score. It is never a win probability.
2. **Observation model** (`analysis/observations.py`)
   - `Observation` is one validated, timestamped snapshot: candle geometry,
     estimated prices (only when calibrated), quality verdict, detection
     method/confidence, reconstruction fit, calibration dictionary, frame
     index/monotonic timestamp, capture region, frame size and analysis time.
   - `CandleObservation` keeps pixel geometry always and prices as `None` when
     the chart was not calibrated — no invented values.
   - `to_record()` produces a primitive, JSON-serializable record.
   - `observation_signature()` builds a geometry signature for duplicate
     suppression; horizontal position is deliberately excluded because the
     chart scrolls.
   - `ObservationTracker` suppresses identical geometry and classifies each
     new snapshot as `new`, `continuing` or `jump`, including a candle-count
     delta.
3. **Local SQLite persistence** (`data/observations.py`)
   - Append-only `observations` table, schema version 1, WAL journaling and
     indexes on `(session_id, captured_at)` and `captured_at`.
   - `INSERT OR IGNORE` on the unique `observation_id` makes re-saves harmless;
     `count()` and `recent()` filter by session and round-trip the JSON columns
     back into Python objects.
   - Failures are **non-fatal**: an unwritable path, a locked database or a
     newer schema disables persistence for the session, records the error and
     returns `False`; capture and analysis continue.
4. **Observation panel** (`ui/observation_panel.py`)
   - Stored count, data-quality score (colour-coded by level), continuity,
     last-frame time, session id and database path.
   - Explicit notices for stored / duplicate / not-stored frames with the
     reason, plus a **Store validated observations** toggle.
   - PHASE 4 badge.
5. **Dashboard wiring** (`ui/dashboard.py`)
   - Per-capture-session id, fresh tracker, storage lifecycle and stored count.
   - Each analyzed frame is assessed, then only usable frames are stored.
   - The worker now emits `(analysis, exact source frame, metadata)` and the
     metadata carries the capture stats used by the quality gate.
   - Title `Phase 4 · Observations`, footer `PHASE 4/8`, store toggle persisted
     as `AnalysisConfig.store_observations`.
   - The database is closed cleanly on application close.
6. **Configuration** — `APP_VERSION = "0.4.0-phase4"`,
   `AnalysisConfig.store_observations`, `AppConfig.version = 3`,
   `default_observation_path()`.
7. **Tests** — 25 new (97 total), covering quality checks and the hard gate,
   observation construction and serialization, duplicate/continuity semantics,
   SQLite schema/round-trip/failure paths, panel rendering and the full
   dashboard storage flow, plus a regression test that the worker does not
   re-analyze a frame without new input.

## Data-quality score

```
score = 100 × (
    0.18 · min(1, confidence / 0.60)
  + 0.12 · min(1, candle_count / 5)
  + 0.18 · extraction_quality / 100
  + 0.08 · spacing_regularity
  + 0.07 · color_purity
  + 0.05 · (1 − splits / candle_count)
  + 0.14 · reconstruction_fit / 100
  + 0.06 · (1.0 if calibrated else 0.35)
  + 0.12 · capture_factor
)
```

`capture_factor` combines capture state, measured FPS, frame age and p95
latency against the configured latency threshold.

**Hard gate (all required for storage):**

| Condition | Requirement |
|---|---|
| Analysis | not suppressed |
| Detection confidence | ≥ 0.30 |
| Visible candles | ≥ 3 |
| Extraction quality | ≥ 45 / 100 |
| Reconstruction report | present and usable |
| Capture health | `RUNNING`, ≥ 9.5 FPS, age ≤ 1 s, p95 ≤ latency threshold |
| Score | ≥ 60 |

Levels: `good` = usable **and** ≥ 80; `degraded` = usable but < 80, or
unusable but ≥ 60; `poor` = < 60 or otherwise unusable.

## SQLite schema (version 1)

```sql
CREATE TABLE observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    frame_index INTEGER NOT NULL,
    monotonic_ts REAL NOT NULL,
    region_json TEXT,
    frame_width INTEGER NOT NULL,
    frame_height INTEGER NOT NULL,
    candle_count INTEGER NOT NULL,
    continuity TEXT NOT NULL,
    count_delta INTEGER NOT NULL,
    quality_score REAL NOT NULL,
    quality_level TEXT NOT NULL,
    usable INTEGER NOT NULL,
    detection_method TEXT,
    detection_confidence REAL NOT NULL,
    reconstruction_fit REAL,
    calibrated INTEGER NOT NULL,
    calibration_json TEXT,
    analysis_ms REAL NOT NULL,
    candles_json TEXT NOT NULL,
    issues_json TEXT NOT NULL
);
```

The app only inserts and reads; it never rewrites or deletes rows. The
database stores measured pixels and estimated prices, never ticks, signals or
trades.

## Duplicate and continuity semantics

- **Duplicate** — the quantized geometry signature (candle count, per-candle
  direction, range and body height, signed body move, all rounded to 2 px)
  matches the previous stored snapshot. Marked `same`, not written.
- **new** — first snapshot of the session.
- **continuing** — vertical range overlap ≥ 25 % of the union, or a
  count change ≤ 1 combined with a similar bull ratio (≤ 0.40 difference).
- **jump** — neither holds; indicates a chart reset, region change or
  unrelated snapshot.
- `count_delta` records the change in visible candle count.

## Verification evidence

- `python -m ruff check --select F,E9 .` → clean.
- `python -m pytest -q` → **97 passed**.
- `python scripts/render_phase4.py` (synthetic 640×400 chart, plot 560×320,
  8 candles):
  - vision quality 87/100, reconstruction fit 99/100, coverage/precision 100 %;
  - data-quality score **97/100**, level `good`;
  - exactly **one** observation stored, continuity `new`;
  - a byte-identical frame was suppressed as a **duplicate** with no extra row;
  - dashboard and panel PNGs written to `%TEMP%\otc_vision_preview\`
    (`dashboard_phase4.png`, `observation_panel.png`,
    `observations_phase4.sqlite3`); inspected visually.
- Deliberate failure cases (tests):
  - blank frame → `poor`, not usable, no database file created;
  - missing reconstruction report → blocked by the fidelity check;
  - unhealthy capture stats → capture check fails, storage blocked;
  - uncalibrated chart → still storable, `prices_available` false, pixel-only;
  - unwritable database path and newer schema → storage disabled, no exception;
  - duplicate observation id → ignored, count stays 1.
- `python scripts/verify_ui.py` launches the real application as
  `OTC Vision Scanner · Phase 4 · Observations` and closes cleanly.

## Bugs found and fixed during Phase 4

- **Repeated analysis of one frame.** The worker re-analyzed the last frame at
  every interval even when no new frame had arrived, so a stored observation
  was immediately followed by a synthetic duplicate. The worker now tracks a
  pending flag and only analyzes newly submitted frames; a regression test
  asserts no second emission without a new submit.
- **Storage gate did not require capture health.** An unhealthy capture could
  still pass the hard gate while only lowering the score. `capture_ok` is now a
  hard requirement, matching the documented gate.
- **Fidelity check was optional.** A missing reconstruction report previously
  passed the usable gate; the frame is now blocked when no fidelity report
  exists, because a frame that cannot be compared is not stored.
- **Missing capture stats were treated as acceptable.** They now fail the
  capture check and block storage, and the level reflects that (`degraded`).
- **Observation panel did not reset between frames.** `_reset_chart()` now
  clears the quality/continuity/last-frame tiles and the tracker when scanning
  stops or the region/calibration changes.

## Known limitations (Phase 4)

- An observation is a validated screenshot snapshot, not a market tick. It
  inherits the Phase 2 heuristics, manual axis calibration and frame timing.
- Duplicate suppression is geometric and conservative: a genuinely new chart
  that keeps identical candle shapes can be classified as a duplicate.
- The reconstruction/quality figures are local measurement checks, not
  independent ground truth and not a probability of a correct trade.
- Continuity is a heuristic overlay on snapshots; it is not a tick-by-tick
  reconstruction of the market.
- No technical analysis, confluence score, CALL/PUT or outcome is produced in
  this phase. `WAIT` remains a placeholder state.

## Gate for Phase 5

Phase 4 is stable: every stored observation passes an explicit data-quality
gate, duplicates and continuity are handled, persistence is local and
non-fatal, and the full suite plus the rendered dashboard and the real app
pass. Phase 5 may now build technical analysis on top of these validated,
timestamped observations (indicators, five expiration strategies and
multi-timeframe comparison). Signal scoring, CALL/PUT decisions and trade
lifecycle remain gated to Phase 6.
