"""Capture-source panel: Brave window selection, region, FPS and controls."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

from config import CAPTURE_FPS_BOUNDS, DEFAULT_CAPTURE_FPS
from vision.screen_capture import CaptureStats, SessionInfo
from vision.window_detection import WindowInfo, is_brave_window
from ui.theme import COLORS
from ui.widgets import Card, Separator, StatTile


class CapturePanel(Card):
    startRequested = Signal()
    pauseRequested = Signal()
    stopRequested = Signal()
    selectRegionRequested = Signal()
    useWindowRequested = Signal()
    refreshWindowsRequested = Signal()
    windowSelectionChanged = Signal()
    fpsChanged = Signal(int)
    scanRequested = Signal()  # New: On-demand scan signal

    def __init__(
        self,
        target_fps: int = DEFAULT_CAPTURE_FPS,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Capture source", parent=parent)
        self._windows: list[WindowInfo] = []
        self._selected_handle: int | None = None
        self._paused = False

        subtitle = QLabel(
            "Pixels only \u2014 no account access, no automation."
        )
        subtitle.setProperty("role", "muted")
        subtitle.setWordWrap(True)
        self.body.addWidget(subtitle)

        # -- window selection ------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(6)
        self.window_combo = QComboBox()
        self.window_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.window_combo.setMinimumContentsLength(18)
        self.window_combo.setToolTip("Detected top-level windows. Brave windows are listed first.")
        self.window_combo.currentIndexChanged.connect(self._on_window_changed)
        row.addWidget(self.window_combo, 1)

        refresh = QPushButton("\u21bb")
        refresh.setProperty("role", "ghost")
        refresh.setFixedWidth(34)
        refresh.setToolTip("Refresh the window list")
        refresh.clicked.connect(lambda: self.refreshWindowsRequested.emit())
        row.addWidget(refresh)
        self.body.addLayout(row)

        brave_row = QHBoxLayout()
        self.brave_only = QCheckBox("Brave windows only")
        self.brave_only.setChecked(True)
        self.brave_only.toggled.connect(lambda _checked: self._apply_window_filter())
        brave_row.addWidget(self.brave_only)
        brave_row.addStretch(1)
        self.body.addLayout(brave_row)

        source_buttons = QHBoxLayout()
        source_buttons.setSpacing(6)
        self.use_window_btn = QPushButton("Use window bounds")
        self.use_window_btn.setProperty("role", "ghost")
        self.use_window_btn.clicked.connect(lambda: self.useWindowRequested.emit())
        source_buttons.addWidget(self.use_window_btn)
        self.region_btn = QPushButton("Select region\u2026")
        self.region_btn.setProperty("role", "ghost")
        self.region_btn.clicked.connect(lambda: self.selectRegionRequested.emit())
        source_buttons.addWidget(self.region_btn)
        self.body.addLayout(source_buttons)

        self.region_label = QLabel("No region selected")
        self.region_label.setProperty("role", "mono")
        self.region_label.setWordWrap(True)
        self.body.addWidget(self.region_label)

        self.body.addWidget(Separator())

        # -- capture controls -------------------------------------------------
        controls = QHBoxLayout()
        controls.setSpacing(6)
        
        # On-demand scan button (prominent)
        self.scan_btn = QPushButton("SCAN CHART")
        self.scan_btn.setProperty("role", "primary")
        self.scan_btn.setMinimumHeight(40)
        self.scan_btn.setToolTip(
            "Execute a single on-demand scan: capture burst, verify stability, analyze chart, return signal"
        )
        self.scan_btn.clicked.connect(lambda: self.scanRequested.emit())
        controls.addWidget(self.scan_btn, 2)
        
        # Separator between scan and live mode
        separator_line = QLabel("|")
        separator_line.setProperty("role", "muted")
        controls.addWidget(separator_line)
        
        # Legacy continuous scanning controls (kept for compatibility)
        self.start_btn = QPushButton("Start scanning")
        self.start_btn.setProperty("role", "ghost")
        self.start_btn.clicked.connect(lambda: self.startRequested.emit())
        controls.addWidget(self.start_btn, 1)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setProperty("role", "ghost")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(lambda: self.pauseRequested.emit())
        controls.addWidget(self.pause_btn)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setProperty("role", "danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(lambda: self.stopRequested.emit())
        controls.addWidget(self.stop_btn)
        self.body.addLayout(controls)

        fps_row = QHBoxLayout()
        fps_caption = QLabel("TARGET CAPTURE RATE")
        fps_caption.setProperty("role", "tiny")
        fps_row.addWidget(fps_caption)
        fps_row.addStretch(1)
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(*CAPTURE_FPS_BOUNDS)
        self.fps_spin.setValue(max(CAPTURE_FPS_BOUNDS[0], min(CAPTURE_FPS_BOUNDS[1], int(target_fps))))
        self.fps_spin.setSuffix(" FPS")
        self.fps_spin.setFixedWidth(92)
        self.fps_spin.setToolTip(
            "Target capture rate (10\u201320 FPS). The engine measures actual timing "
            "and reports dropped schedule slots."
        )
        self.fps_spin.valueChanged.connect(self._on_fps_changed)
        fps_row.addWidget(self.fps_spin)
        self.body.addLayout(fps_row)

        # -- measured statistics ----------------------------------------------
        grid = QGridLayout()
        grid.setSpacing(6)
        self.fps_tile = StatTile("Actual FPS", "\u2014")
        self.capture_tile = StatTile("Grab latency", "\u2014")
        self.process_tile = StatTile("Process latency", "\u2014")
        self.age_tile = StatTile("Frame age", "\u2014")
        self.frames_tile = StatTile("Frames", "0")
        self.missed_tile = StatTile("Missed slots", "0")
        for index, tile in enumerate(
            (
                self.fps_tile,
                self.capture_tile,
                self.process_tile,
                self.age_tile,
                self.frames_tile,
                self.missed_tile,
            )
        ):
            grid.addWidget(tile, index // 3, index % 3)
        self.body.addLayout(grid)

        self.env_label = QLabel("Capture environment not probed yet")
        self.env_label.setProperty("role", "tiny")
        self.env_label.setWordWrap(True)
        self.body.addWidget(self.env_label)

        self._sync_window_buttons()

    # -- windows ----------------------------------------------------------
    def set_windows(self, windows: list[WindowInfo], selected_handle: int | None = None) -> None:
        self._windows = list(windows)
        self._selected_handle = selected_handle
        if selected_handle is not None:
            match = next((w for w in windows if w.handle == selected_handle), None)
            if match is not None:
                self.brave_only.setChecked(is_brave_window(match))
        brave_count = sum(1 for w in windows if is_brave_window(w))
        self.brave_only.setText(f"Brave windows only ({brave_count})")
        self.brave_only.setEnabled(brave_count > 0)
        if brave_count == 0:
            self.brave_only.setChecked(False)
        self._apply_window_filter()

    def _apply_window_filter(self) -> None:
        previous = self.selected_handle()
        items = self._windows
        if self.brave_only.isChecked():
            filtered = [w for w in self._windows if is_brave_window(w)]
            if filtered:
                items = filtered

        self.window_combo.blockSignals(True)
        self.window_combo.clear()
        if not items:
            self.window_combo.addItem("No windows detected \u2014 select a region manually", None)
        else:
            for window in items:
                prefix = "\u25cf " if is_brave_window(window) else "   "
                self.window_combo.addItem(f"{prefix}{window.label}", window.handle)
            target = previous if previous is not None else self._selected_handle
            index = self.window_combo.findData(target)
            self.window_combo.setCurrentIndex(index if index >= 0 else 0)
        self.window_combo.blockSignals(False)
        self._sync_window_buttons()

    def selected_handle(self) -> int | None:
        data = self.window_combo.currentData()
        return int(data) if data is not None else None

    def selected_window(self) -> WindowInfo | None:
        handle = self.selected_handle()
        if handle is None:
            return None
        return next((w for w in self._windows if w.handle == handle), None)

    def _on_window_changed(self, _index: int) -> None:
        self._sync_window_buttons()
        self.windowSelectionChanged.emit()

    def _sync_window_buttons(self) -> None:
        self.use_window_btn.setEnabled(self.selected_window() is not None)

    # -- region -----------------------------------------------------------
    def set_region(self, region: dict[str, int] | None) -> None:
        if region:
            self.region_label.setText(
                f"{region['w']} \u00d7 {region['h']} px at ({region['x']}, {region['y']})"
            )
            self.region_btn.setText("Change region\u2026")
        else:
            self.region_label.setText("No region selected")
            self.region_btn.setText("Select region\u2026")

    # -- FPS --------------------------------------------------------------
    def fps(self) -> int:
        return int(self.fps_spin.value())

    def set_fps(self, value: int) -> None:
        self.fps_spin.blockSignals(True)
        self.fps_spin.setValue(int(value))
        self.fps_spin.blockSignals(False)

    def _on_fps_changed(self, value: int) -> None:
        self.fpsChanged.emit(int(value))

    # -- state ------------------------------------------------------------
    def set_running(self, running: bool, paused: bool = False) -> None:
        self._paused = paused
        self.start_btn.setEnabled(not running)
        self.pause_btn.setEnabled(running)
        self.stop_btn.setEnabled(running)
        self.pause_btn.setText("Resume" if paused else "Pause")
        self.fps_spin.setEnabled(not running)

    def set_environment(self, info: SessionInfo, support_note: str = "") -> None:
        status = "capture OK" if info.capture_ok else "capture unavailable"
        self.env_label.setText(
            f"{info.backend} \u00b7 {info.monitor_count} monitor(s) \u00b7 {status}"
        )
        details = [info.detail] + list(info.warnings)
        if support_note:
            details.append(f"Window enumeration: {support_note}")
        self.env_label.setToolTip("\n\n".join(part for part in details if part))
        if info.capture_ok:
            self.env_label.setStyleSheet("color: #6F8295;")
        else:
            self.env_label.setStyleSheet(f"color: {COLORS['warn']};")

    # -- metrics ----------------------------------------------------------
    def update_stats(self, stats: CaptureStats, processing_ms: float) -> None:
        fps_color = COLORS["bull"] if stats.measured_fps >= 9.5 else COLORS["warn"]
        self.fps_tile.set_value(f"{stats.measured_fps:.1f}", fps_color)
        self.capture_tile.set_value(f"{stats.avg_capture_ms:.1f} ms")
        self.process_tile.set_value(f"{processing_ms:.1f} ms" if processing_ms > 0 else "\u2014")
        if stats.last_frame_age_s is None:
            self.age_tile.set_value("\u2014")
        else:
            age = stats.last_frame_age_s
            self.age_tile.set_value(
                f"{age * 1000:.0f} ms" if age < 1 else f"{age:.2f} s",
                COLORS["danger"] if age > 1.0 else None,
            )
        self.frames_tile.set_value(str(stats.frames))
        self.missed_tile.set_value(
            str(stats.missed_schedule),
            COLORS["warn"] if stats.missed_schedule else None,
        )

    def reset_stats(self) -> None:
        self.fps_tile.set_value("\u2014")
        self.capture_tile.set_value("\u2014")
        self.process_tile.set_value("\u2014")
        self.age_tile.set_value("\u2014")
        self.frames_tile.set_value("0")
        self.missed_tile.set_value("0")
