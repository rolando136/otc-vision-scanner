# Phase 8: Expanded settings and About dialog

**Status**: Complete  
**Version**: v1.0.0  
**Test coverage**: 150 passing tests

---

## Objective

Phase 8 provides full user control over all tunable parameters through an expanded
settings dialog, and displays version info, safety contract, and local data paths
through an About dialog. This completes the v1.0 feature set.

---

## Deliverables

### 1. Expanded Settings Dialog (`ui/settings.py`)

The settings dialog now exposes **all configurable parameters** across three logical tabs:

#### Signal Gates Tab
- **Minimum confluence score** (70-95): Hard gate for advisory emission
- **Score separation** (5-60): Bull vs bear score difference required for CALL/PUT
- **Data quality threshold** (70-100): Minimum DQ gate for analysis
- **Maximum latency** (5-100 ms): Processing time limit

#### Capture Tab
- **Target frame rate** (10-20 FPS): Screen capture frequency
- Higher FPS increases CPU usage but provides fresher frames

#### Analysis Tab
- **Analysis interval** (250-2000 ms): Background analysis frequency
- Controls how often new frames are processed by the vision pipeline

All settings are persisted to `config.json` and applied immediately. Changes to
capture FPS or analysis interval are logged but require capture restart to take effect.

### 2. About Dialog (`ui/about_dialog.py`)

The About dialog displays:

- **Version info**: Current release version (v1.0.0)
- **Safety contract**: Read-only guarantees, no trade execution, no credentials
- **Capabilities summary**: What the scanner does and doesn't do
- **Credits**: Built with PySide6, OpenCV, NumPy, mss
- **Local data paths**: 
  - Configuration file location
  - Observations database location
  - Signal history database location
- **Privacy note**: All data stored locally, no external transmission

The About dialog is accessible from the dashboard header next to the Settings button.

### 3. Version Update

- `APP_VERSION` updated from `0.7.0-phase7` to `1.0.0`
- Window title changed from "Phase 7 · Signal history" to "v1.0.0"
- Status bar changed from "PHASE 7/8" to "v1.0.0"

---

## Implementation Details

### Settings Dialog Changes

**Before (Phase 6-7)**:
- Single-page dialog exposing only signal gates
- Hardcoded capture FPS and analysis interval in config defaults
- No user control over timing parameters

**After (Phase 8)**:
- Three-tab dialog with logical grouping:
  1. Signal gates (Phase 6 parameters)
  2. Capture (FPS control)
  3. Analysis (interval control)
- All tunable parameters exposed with sliders and spinboxes
- Help text explaining each parameter's impact
- Instant persistence to `config.json`

### Dashboard Integration

```python
# Settings button now passes all three config objects
dialog = SettingsDialog(
    self.config.signals,
    self.config.capture,
    self.config.analysis,
    self,
)

# About button opens new About dialog
dialog = AboutDialog(
    config_path=self.store.path,
    observation_path=self.observations.path,
    signal_history_path=self.signal_history.path,
    parent=self,
)
```

Changes to `analysis_interval_ms` are applied to the running analysis worker via
`self._analysis_worker.set_interval()` for immediate effect without restart.

---

## Safety Contract (from About Dialog)

OTC Vision Scanner is a **read-only** desktop tool. It observes screen pixels
and provides technical confluence scores based on visible chart data.

- Never executes trades or clicks trading buttons
- Never accesses account credentials or cookies
- Only reads screen pixels from your selected region
- Confluence scores are technical checklists, not win probabilities
- No market data is fabricated; estimated prices inherit pixel resolution
- Snapshot-based outcomes are price-direction proxies, not trade P/L

**Not financial advice. Use at your own risk.**

---

## Testing

All 150 tests pass, including:

- Phase 7 signal history lifecycle tests
- Walk-forward validation tests
- Settings dialog integration tests
- Dashboard wiring tests (updated for v1.0.0 version strings)

Test assertions updated:
- `test_dashboard_confirms_and_resets_the_signal_lifecycle` now checks for "v1.0.0"
  instead of "Phase 7" in window title and status bar

---

## User Impact

### For New Users

- **Settings dialog** provides clear control over all tunable parameters with
  explanatory help text
- **About dialog** clarifies what the scanner does and doesn't do, reinforcing
  safety guarantees
- **Version display** in window title and status bar makes it clear which release
  is running

### For Existing Users

- No breaking changes to config file format
- Existing `config.json` loads cleanly; new parameters use existing defaults
- Settings dialog is backward-compatible with Phase 7 signal gates

---

## Known Limitations

- **Capture FPS changes** require capture restart to take effect (logged but not
  enforced by UI)
- **Analysis interval changes** are applied immediately but may not be visible
  until next analysis cycle
- **No packaging/installer** in Phase 8 scope (deferred for future work)
- **No comprehensive user documentation** beyond in-app help text (deferred)

---

## Files Changed

### New Files
- `ui/about_dialog.py`: Phase 8 About dialog

### Modified Files
- `config.py`: Version updated to `1.0.0`
- `ui/settings.py`: Expanded to three-tab dialog with capture and analysis settings
- `ui/dashboard.py`: Wired About button, updated `_open_settings()` to handle all
  config objects, changed window title/status to v1.0.0
- `tests/test_signal_panel.py`: Updated assertions for v1.0.0 version strings
- `README.md`: Updated Phase 8 status to Complete, current release to v1.0.0

---

## Next Steps (Beyond Phase 8)

Phase 8 completes the core v1.0 feature set. Future work could include:

1. **Packaging**: PyInstaller spec, Windows executable, installer
2. **User documentation**: Comprehensive guide with screenshots, troubleshooting, FAQ
3. **Render verification**: Automated UI verification script for Phase 8 dialogs
4. **Additional settings**: Scanning mode, expiration profiles, theme selection
5. **Export functionality**: Signal history CSV export, observation data export

---

## Verification

To verify Phase 8 implementation:

1. **Run tests**: `python -m pytest -q` → 150 passing
2. **Launch app**: `python main.py`
3. **Open Settings**: Click "Settings" button in dashboard header
   - Verify three tabs: Signal gates, Capture, Analysis
   - Adjust sliders and spinboxes, verify values update
   - Click "Save settings", verify config persisted
4. **Open About**: Click "About" button in dashboard header
   - Verify version shows "1.0.0"
   - Verify safety contract displayed
   - Verify local data paths shown correctly
5. **Check version display**: 
   - Window title shows "OTC Vision Scanner v1.0.0"
   - Status bar shows "v1.0.0 · [config path]"

---

**Phase 8 complete. All planned Phase 8 deliverables implemented and tested.**
