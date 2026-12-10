# Phase 1 report — Capture foundation

Date: 2026-12-09
Version: `0.1.0-phase1`
Status: **complete and verified**

## Delivered

1. PySide6 dashboard with dark theme, branded header, clock, status chips.
2. Brave-focused window enumeration (Win32 `EnumWindows`, Linux `wmctrl`),
   client-area geometry, minimized/cloaked filtering, DPI awareness.
3. Manual chart-region selection from a scaled desktop snapshot and window-bound
   shortcut, with physical-pixel mapping and validation.
4. `mss` capture engine in a `QThread`:
   - target 10–20 FPS, measured actual FPS,
   - average/p95 grab latency, jitter, missed schedule slots,
   - real monotonic observation timestamps and wall-clock UTC time,
   - pause/resume/stop without synthetic ticks,
   - explicit wayland/headless/permission failure messages.
5. Live raw-pixel preview with LIVE/STALE badge, resolution and latency overlay.
6. One-shot screenshot capture saved as PNG for verification.
7. Persistence of capture region, FPS, selected window, asset, expiration focus
   and Phase 6 gate settings (JSON, atomic write).
8. Independent readiness checklist (idle vs. failing), diagnostics log panel.
9. Settings dialog for minimum score (70–95), score separation, data-quality
   threshold and latency threshold.
10. Tests and visual verification scripts.

## Verification evidence

- `python -m pytest -q` → **33 passed**.
- Real app launch on Windows 11: capture backend `mss / Windows desktop`,
  1 monitor, test grab OK; window enumeration found Brave windows.
- Live worker test and dashboard end-to-end test received real BGRA frames from
  the display (96×64), updated preview and stats, paused and stopped cleanly.
- UI render verified at 1440×900 via `scripts/render_dashboard.py`; dashboard and
  settings dialog inspected visually.

## Bugs found and fixed during Phase 1

- `mss.grab` requires `left/top/width/height`; the app's `x/y/w/h` region had to
  be translated at the capture boundary. Caught by a real-frame test.
- Qt `QComboBox` has no `editingFinished`; commit now uses the internal line edit.
- Windows outer window bounds include shadow margins outside the virtual screen;
  region capture now uses the client area and rejects out-of-bounds regions.
- Placeholder text overflowed its paint rectangle; text now wraps deliberately.
- Capture controls overflowed the 900 px viewport; layout compacted and
  "Refresh screenshot" moved to the preview header.
- Added a self-capture guard: capture is blocked when the scanner window
  overlaps the selected region.
- Manual snapshots hide the dashboard when it overlaps the region, and a failed
  snapshot re-shows the window before any error dialog (regression test added).

## Known limitations (by design in Phase 1)

- Occluded windows capture whatever is on top; minimized windows are refused.
- mss on Wayland relies on X11/XWayland; no PipeWire portal capture yet.
- No chart/candle extraction, no analysis, no signals, no database, no backtest.
- Black frames from protected surfaces are not yet detected; the user must verify
  the preview.

## Gate for Phase 2

Phase 1 is stable: tests pass, real capture is measured, errors are surfaced and
the application is strictly read-only. Phase 2 may begin.
