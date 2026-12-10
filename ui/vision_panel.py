"""Chart-vision status panel (Phase 2 vision, Phase 4 quality gate)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from analysis.pipeline import ChartAnalysis
from ui.theme import COLORS
from ui.widgets import Card, StatTile


class VisionPanel(Card):
    """Shows detection/extraction diagnostics and calibration actions.

    No score here is a win probability. ``quality`` describes how confidently
    the app could see and measure the chart in the current frame.
    """

    enabledToggled = Signal(bool)
    overlayToggled = Signal(bool)
    calibrateRequested = Signal()
    clearCalibrationRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Chart vision", parent=parent)
        badge = QLabel("VISION")
        badge.setProperty("role", "tiny")
        badge.setStyleSheet(f"color: {COLORS['accent_dim']}; font-size: 9px;")
        self.add_header_widget(badge)

        toggles = QHBoxLayout()
        toggles.setSpacing(14)
        self.enabled_box = QCheckBox("Analyze frames")
        self.enabled_box.setChecked(True)
        self.enabled_box.setStyleSheet("font-size: 11px; color: #9CAFC1;")
        self.overlay_box = QCheckBox("Overlay")
        self.overlay_box.setChecked(True)
        self.overlay_box.setStyleSheet("font-size: 11px; color: #9CAFC1;")
        toggles.addWidget(self.enabled_box)
        toggles.addWidget(self.overlay_box)
        toggles.addStretch(1)
        self.body.addLayout(toggles)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.plot_tile = StatTile("Plot")
        self.candles_tile = StatTile("Candles")
        self.pitch_tile = StatTile("Pitch")
        self.quality_tile = StatTile("Vision quality")
        grid.addWidget(self.plot_tile, 0, 0)
        grid.addWidget(self.candles_tile, 0, 1)
        grid.addWidget(self.pitch_tile, 1, 0)
        grid.addWidget(self.quality_tile, 1, 1)
        self.body.addLayout(grid)

        self.bounds_label = QLabel()
        self.bounds_label.setProperty("role", "mono")
        self.bounds_label.setWordWrap(True)
        self.body.addWidget(self.bounds_label)

        self.calibration_label = QLabel()
        self.calibration_label.setProperty("role", "muted")
        self.calibration_label.setWordWrap(True)
        self.body.addWidget(self.calibration_label)

        self.issues_label = QLabel()
        self.issues_label.setProperty("role", "muted")
        self.issues_label.setWordWrap(True)
        self.body.addWidget(self.issues_label)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.calibrate_btn = QPushButton("Calibrate prices\u2026")
        self.calibrate_btn.setProperty("role", "ghost")
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setProperty("role", "ghost")
        actions.addWidget(self.calibrate_btn)
        actions.addWidget(self.clear_btn)
        actions.addStretch(1)
        self.body.addLayout(actions)

        self.enabled_box.toggled.connect(self.enabledToggled)
        self.overlay_box.toggled.connect(self.overlayToggled)
        self.calibrate_btn.clicked.connect(self.calibrateRequested)
        self.clear_btn.clicked.connect(self.clearCalibrationRequested)

        self.update_analysis(None)

    def set_controls(self, *, enabled: bool, overlay: bool) -> None:
        for box, value in ((self.enabled_box, enabled), (self.overlay_box, overlay)):
            box.blockSignals(True)
            box.setChecked(value)
            box.blockSignals(False)

    def update_analysis(
        self,
        analysis: ChartAnalysis | None,
        *,
        calibration_stale: bool = False,
        calibrated: bool = False,
    ) -> None:
        if analysis is None:
            self.plot_tile.set_value("\u2014")
            self.candles_tile.set_value("\u2014")
            self.pitch_tile.set_value("\u2014")
            self.quality_tile.set_value("\u2014")
            self.bounds_label.setText("Waiting for live frames to analyze the selected region.")
            self._set_calibration_text(calibrated, calibration_stale, None)
            self.issues_label.setText(
                "Detection and extraction run locally. Phase 4 validates data "
                "quality and stores only usable observations; no signal is "
                "produced in this build."
            )
            self.issues_label.setStyleSheet("")
            return

        bounds = analysis.bounds
        if bounds is not None:
            self.plot_tile.set_value(f"{bounds.w}\u00d7{bounds.h}")
            self.bounds_label.setText(
                f"{bounds.method} \u00b7 {bounds.confidence * 100:.0f}% structural "
                f"confidence \u00b7 grid {len(bounds.grid_x)}\u00d7{len(bounds.grid_y)}"
            )
        else:
            self.plot_tile.set_value("\u2014", COLORS["danger"])
            self.bounds_label.setText("No chart plot detected in this frame.")

        self.candles_tile.set_value(str(analysis.candle_count))
        self.pitch_tile.set_value(
            f"{analysis.series.pitch:.1f} px" if analysis.series.pitch else "\u2014"
        )
        quality = analysis.quality
        color = (
            COLORS["bull"]
            if quality >= 70
            else COLORS["warn"]
            if quality >= 45
            else COLORS["danger"]
        )
        self.quality_tile.set_value(f"{quality:.0f}", color)

        self._set_calibration_text(calibrated, calibration_stale, analysis)

        if analysis.suppressed:
            self.issues_label.setText(
                "SUPPRESSED \u00b7 " + (" \u00b7 ".join(analysis.issues[:3]) or "insufficient evidence")
            )
            self.issues_label.setStyleSheet(f"color: {COLORS['warn']}; font-size: 10px;")
        elif analysis.issues:
            self.issues_label.setText(" \u00b7 ".join(analysis.issues[:3]))
            self.issues_label.setStyleSheet("")
        else:
            self.issues_label.setText(
                "Chart visible and measurable. Signal logic applies the Phase 6 "
                "hard gates and confirmation."
            )
            self.issues_label.setStyleSheet("")

    def _set_calibration_text(
        self,
        calibrated: bool,
        stale: bool,
        analysis: ChartAnalysis | None,
    ) -> None:
        if stale:
            self.calibration_label.setText(
                "Prices stale: the capture region changed. Calibrate again."
            )
            self.calibration_label.setStyleSheet(f"color: {COLORS['warn']}; font-size: 10px;")
            return
        if not calibrated:
            self.calibration_label.setText(
                "Prices uncalibrated: candles are measured in pixels only."
            )
            self.calibration_label.setStyleSheet("")
            return
        if analysis is not None and analysis.calibration is not None:
            unit = analysis.calibration.price_per_pixel
            self.calibration_label.setText(
                f"Estimated axis mapping \u00b7 slope {unit:.3g}/px \u00b7 "
                "not a broker quote"
            )
        else:
            self.calibration_label.setText(
                "Axis prices configured; waiting for a detectable plot."
            )
        self.calibration_label.setStyleSheet("")
