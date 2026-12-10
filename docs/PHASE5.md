# Phase 5 report — Visible-candle technical analysis

Date: 2026-12-09
Version: `0.5.0-phase5`
Status: **complete and verified**

## Scope

Phase 5 turns a *usable* Phase 4 observation into a technical read over the
visible candles: indicator values, short/medium/long horizon comparisons, and a
bias profile for each of the five standard expirations. It deliberately does
**not** produce a confluence score, a CALL/PUT decision, a win probability or a
trade outcome. The Phase 6 signal engine remains unapproved and the signal card
stays **WAIT / ENGINE PENDING**.

## Delivered

1. **Aligned indicator math** (`analysis/indicators.py`)
   - `sma`, `ema`, `rsi`, `true_range`/`atr`, `bollinger_bands`, `macd`,
     `linear_slope`/`normalized_slope`, `trend_structure` and `momentum_score`.
   - Every function returns one entry per input value, with `None` wherever the
     value cannot be measured yet (warm-up or non-finite input). Nothing is
     back-filled or extrapolated, so a caller can always tell measured from
     missing.
   - `CandleValue` carries open/high/low/close in price-like units; body, range,
     direction and typical price are derived properties.
2. **Technical adapter** (`analysis/technical.py`)
   - `analyze_technical(analysis, expirations=...)` reads a `ChartAnalysis`.
     Suppressed frames and fewer than `MIN_TECH_CANDLES = 4` visible candles
     return `None` instead of a guess.
   - Calibrated charts use the estimated prices; uncalibrated charts use relative
     pixel units and state that absolute prices are unavailable.
   - Adaptive periods keep short visible histories readable:

     | Visible candles | EMA | RSI | MACD | BB | ATR | Slope |
     |---|---|---|---|---|---|---|
     | ≥ 40 | 8/21 | 14 | 12/26/9 | 20 | 14 | 10 |
     | ≥ 24 | 5/13 | 12 | 8/17/7 | 12 | 10 | 7 |
     | ≥ 12 | 3/7 | 9 | 5/11/5 | 8 | 7 | 5 |
     | < 12 | 2/4 | 5 | 3/6/3 | 5 | 5 | 3 |
3. **Horizons and expiration profiles**
   - Horizons count *visible candles*: short 6, medium 12, long 24. They are
     never presented as wall-clock timeframes, because the candle period is not
     observable from pixels.
   - Five expiration profiles are sensitivity weightings over the same
     measurements. Weights shift from recent momentum (5s) toward broader
     structure (60s):

     | Expiration | Window (candles) | Heaviest weights |
     |---|---|---|
     | 5s — momentum impulse | 5 | momentum 0.35, EMA 0.20, MACD 0.20 |
     | 10s — EMA continuation | 8 | EMA 0.30, MACD 0.20, momentum 0.20 |
     | 15s — MACD swing | 12 | MACD 0.30, slope 0.20, structure 0.20 |
     | 30s — trend alignment | 18 | structure 0.30, slope 0.30, EMA 0.25 |
     | 60s — structure & range | 28 | structure 0.35, slope 0.30, EMA 0.15 |
   - Each read is `bullish` / `bearish` / `neutral` (threshold ±0.12 of the
     bounded weighted vote) or `unavailable`. `strength` is the magnitude of
     weighted evidence on a 0–100 scale, **not** a probability.
   - `window_used` / `window_preferred` exposes limited history; the 60s profile
     on an 18-candle chart is explicitly labelled short-history-limited.
   - `agreement` summarizes the profile set (`aligned bullish`, `mixed`, etc.)
     without converting it into a score or instruction.
4. **Technical panel** (`ui/technical_panel.py`)
   - Stat tiles for EMA alignment, RSI, MACD and swing structure.
   - The visible-candle horizon line and one row per expiration with direction,
     strength and window coverage.
   - Tooltips restate that the read is technical bias only — not a CALL/PUT
     instruction, forecast or probability.
   - `set_snapshot(None, status=...)` returns the card to a waiting/suppressed
     state with the reason.
5. **Dashboard wiring** (`ui/dashboard.py`)
   - The Phase 5 read runs only when the Phase 4 `DataQuality.usable` verdict is
     true. Unusable frames clear the panel and keep the signal card at WAIT.
   - Usable frames with fewer than four visible candles show an explicit
     insufficient-history message rather than a fabricated read.
   - `_reset_chart()` clears the technical snapshot alongside the rest of the
     chart state.

## Honesty constraints

- No CALL/PUT output, confluence score, win probability or trade lifecycle.
- No invented prices: calibrated estimates are labelled as estimated; otherwise
  the read uses relative pixel units.
- Horizons are candle counts, not seconds; the graph's real candle duration is
  unknown to the app.
- Expiration rows are sensitivity profiles; agreement between them does not
  imply an edge.
- Technical reads are suppressed entirely for frames that fail the Phase 4
  quality gate.

## Tests

Phase 5 adds 18 tests:

- `tests/test_indicators.py` (9): SMA/EMA alignment and warm-up, RSI extremes and
  flat input, ATR, Bollinger bands, MACD on constant input, linear-slope
  recovery, swing structure, and `None`-not-fabricated behavior.
- `tests/test_technical.py` (6): minimum visible history, five bounded
  expiration profiles, horizon counts (not clock timeframes), focused-expiration
  selection, calibrated-vs-pixel adapter, and no read for suppressed/too-short
  charts.
- `tests/test_technical_panel.py` (3): panel rows without trade instructions,
  reset-to-waiting behavior, and dashboard population only from a usable frame
  with the signal card still at WAIT.

Full suite: **115 passed** (`python -m pytest -q`).

Targeted Ruff check on every touched Phase 5 file: **clean**. The wider
repository still has pre-existing diagnostics outside this phase's scope.

## Verification

```bash
python scripts/render_phase5.py   # dashboard + technical-panel PNGs
python scripts/verify_ui.py       # launches the real app and closes it
```

Render (18-candle synthetic uptrend, drawing primitives — not market data):

- stored observations: 1; data quality 98/100; continuity `new`
- visible candles: 18; price source: estimated prices
- agreement: aligned bullish
- 5s 25/100, 10s 44/100, 15s 51/100, 30s 61/100, 60s 64/100 (18/28 candles)
- signal direction: **WAIT**

Outputs: `%TEMP%\otc_vision_preview\dashboard_phase5.png` and
`technical_panel.png`.

The UI verification helper launched `0.5.0-phase5`, found the window
("OTC Vision Scanner · Phase 5 · Technical analysis"), captured it and closed it
cleanly.

## Known limitations

- The EMA overlay on the reconstructed chart is not implemented; EMAs are
  reported numerically in the technical panel, not drawn over candles.
- Indicator periods are adaptive but fixed in code; they are not yet
  user-configurable (Phase 8 settings surface).
- Expiration profiles are heuristics over visible candles with no validated
  predictive claims. Any accuracy work belongs to Phase 7 backtesting.

## Next

Phase 6 — the 85/100 confluence engine, hard WAIT filters and signal lifecycle —
is **not started** and requires explicit approval. Phase 5 produces evidence, not
signals.
