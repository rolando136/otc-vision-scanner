"""Main desktop dashboard for OTC Vision Scanner (Phase 7)."""

from __future__ import annotations

import logging
import math
import sqlite3
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QImage
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from analysis.observations import ObservationTracker, build_observation
from analysis.pipeline import CalibrationSpec, ChartAnalysis
from analysis.quality import DataQuality, assess_quality
from analysis.reconstruction import ReconstructionReport, compare_reconstruction
from analysis.signals import (
    CONFIRMED,
    EXPIRED,
    SignalAssessment,
    SignalEngine,
)
from analysis.technical import TechnicalSnapshot, analyze_technical
from analysis.worker import AnalysisWorker
from config import APP_NAME, APP_TAGLINE, APP_VERSION, EXPIRATIONS
from data.observations import ObservationStore
from data.signal_history import (
    SignalEvent,
    SignalHistoryStore,
    context_fingerprint,
)
from ui.asset_selector import AssetSelector
from ui.about_dialog import AboutDialog
from ui.calibration_dialog import CalibrationDialog
from ui.capture_panel import CapturePanel
from ui.chart_view import ChartView
from ui.compact_signal_widget import CompactSignalWidget
from ui.expiration_selector import ExpirationSelector
from ui.log_view import LogPanel, QtLogHandler
from ui.observation_panel import ObservationPanel
from ui.preview_widget import PreviewWidget
from ui.region_selector import RegionSelectorDialog
from ui.settings import SettingsDialog
from ui.signal_history_panel import SignalHistoryPanel
from ui.signal_panel import SignalPanel
from ui.technical_panel import TechnicalPanel
from ui.theme import COLORS
from ui.vision_panel import VisionPanel
from ui.widgets import Card, LogoWidget, StatusChip
from utils.configuration import ConfigStore
from utils.validation import (
    coerce_region,
    format_region,
    region_within,
    regions_intersect,
)
from vision.screen_capture import (
    CaptureError,
    CaptureStats,
    CaptureWorker,
    SessionInfo,
    default_snapshot_path,
    probe_environment,
    save_frame_png,
    screenshot_once,
)
from vision.window_detection import (
    WindowInfo,
    brave_candidates,
    enumeration_support,
    is_brave_window,
    list_windows,
    window_screen_rect,
)

log = logging.getLogger(__name__)


def _elide(text: str, limit: int = 26) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def _frame_to_qimage(frame) -> QImage:
    """Convert an mss-style BGRA or BGR frame to a detached QImage."""
    if frame.ndim != 3 or frame.shape[2] not in (3, 4):
        raise ValueError(f"Expected BGRA/BGR frame, got shape {frame.shape}")
    
    # Ensure frame is C-contiguous (required for QImage)
    # Cropped frames may not be contiguous, causing BufferError
    if not frame.flags['C_CONTIGUOUS']:
        frame = np.ascontiguousarray(frame)
    
    height, width = frame.shape[:2]
    fmt = (
        QImage.Format.Format_ARGB32
        if frame.shape[2] == 4
        else QImage.Format.Format_BGR888
    )
    image = QImage(
        frame.data,
        int(width),
        int(height),
        int(frame.strides[0]),
        fmt,
    )
    return image.copy()


class Dashboard(QMainWindow):
    def __init__(
        self,
        store: ConfigStore,
        parent: QWidget | None = None,
        *,
        observation_path: str | Path | None = None,
        signal_history_path: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.config = store.load()

        self._worker: CaptureWorker | None = None
        self._stats: CaptureStats | None = None
        self._last_packet = None
        self._processing_ms = 0.0
        self._paused = False
        self._capture_error_shown = False
        self._closing = False
        
        # On-demand snapshot scanner (replaces continuous capture)
        from ui.scan_manager import DashboardScanManager
        self._scan_manager = DashboardScanManager()
        self._scan_in_progress = False
        self._env: SessionInfo | None = None
        self._windows: list[WindowInfo] = []
        self._log_handler: QtLogHandler | None = None
        self._analysis: ChartAnalysis | None = None
        self._technical: TechnicalSnapshot | None = None
        self._data_quality: DataQuality | None = None
        self._signal_engine = SignalEngine()
        self._signal_assessment: SignalAssessment | None = None
        self._last_recorded_signal_id: str | None = None
        self._last_recorded_entry_price: float | None = None
        self._latest_observation = None
        self._latest_observation_saved = False
        self._last_saved_observation = None
        self._unrecorded_confirmation_logged = False
        self._last_analyzed_frame_id: int | None = None
        self._analysis_suppressed: bool | None = None

        self._session_id = self._new_session_id()
        self._tracker = ObservationTracker()
        self.observations = ObservationStore(observation_path)
        if signal_history_path is None and observation_path is not None:
            signal_history_path = Path(observation_path).with_name("signal_history.sqlite3")
        self.signal_history = SignalHistoryStore(signal_history_path)
        self._history_disabled = False
        
        # Compact floating signal widget (stays visible when main window minimizes)
        self._compact_widget: CompactSignalWidget | None = None
        self._stored_count = 0
        self._observation_disabled = False

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(700)
        self._save_timer.timeout.connect(self._save_config)

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(self.config.ui.window_width, self.config.ui.window_height)
        self.setMinimumSize(1180, 760)

        self._build_ui()
        self._install_log_bridge()
        self._connect_signals()

        self._analysis_worker = AnalysisWorker(self)
        self._analysis_worker.analysis_ready.connect(self._on_analysis)
        self._analysis_worker.analysis_failed.connect(self._on_analysis_failed)
        self._analysis_worker.start()

        self._sync_from_config()

        log.info("%s %s starting", APP_NAME, APP_VERSION)
        log.info("Configuration file: %s", self.store.path)

        self._probe_environment()
        self._refresh_windows()
        self._refresh_brave_status()
        self._initialize_signal_history()
        self._refresh_signal_history()

        self._ticker = QTimer(self)
        self._ticker.setInterval(250)
        self._ticker.timeout.connect(self._on_tick)
        self._ticker.start()
        self._on_tick()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root_widget = QWidget()
        root_widget.setObjectName("Root")
        root = QVBoxLayout(root_widget)
        root.setContentsMargins(16, 14, 16, 10)
        root.setSpacing(12)
        self.setCentralWidget(root_widget)

        root.addWidget(self._build_header())
        root.addWidget(self._build_banner())

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_left_column(), 0)
        body.addWidget(self._build_center_column(), 1)
        body.addWidget(self._build_right_column(), 0)
        root.addLayout(body, 1)

        status = QStatusBar()
        status.showMessage("Read-only analysis \u00b7 no trade execution")
        self.setStatusBar(status)
        self._config_status = QLabel(
            f"v{APP_VERSION} \u00b7 {_elide(str(self.store.path), 68)}"
        )
        self._config_status.setToolTip(str(self.store.path))
        status.addPermanentWidget(self._config_status)

    def _build_header(self) -> QWidget:
        card = Card(spacing=0)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout()
        row.setSpacing(12)

        row.addWidget(LogoWidget(40))

        title_column = QVBoxLayout()
        title_column.setSpacing(1)
        title = QLabel(APP_NAME.upper())
        title.setProperty("role", "appTitle")
        title_column.addWidget(title)
        subtitle = QLabel(APP_TAGLINE)
        subtitle.setProperty("role", "appSubtitle")
        title_column.addWidget(subtitle)
        row.addLayout(title_column)
        row.addStretch(1)

        self.brave_chip = StatusChip("Brave \u00b7 checking", COLORS["faint"])
        self.capture_chip = StatusChip("Idle", COLORS["faint"])
        row.addWidget(self.brave_chip)
        row.addWidget(self.capture_chip)

        row.addWidget(self._vertical_rule())

        asset_column = QVBoxLayout()
        asset_column.setSpacing(1)
        asset_caption = QLabel("ACTIVE ASSET")
        asset_caption.setProperty("role", "caption")
        asset_column.addWidget(asset_caption)
        self.asset_label = QLabel(_elide(self.config.signals.asset, 24))
        self.asset_label.setProperty("role", "value")
        self.asset_label.setToolTip(self.config.signals.asset)
        self.asset_label.setMinimumWidth(120)
        asset_column.addWidget(self.asset_label)
        row.addLayout(asset_column)

        row.addWidget(self._vertical_rule())

        time_column = QVBoxLayout()
        time_column.setSpacing(1)
        time_caption = QLabel("LOCAL TIME")
        time_caption.setProperty("role", "caption")
        time_column.addWidget(time_caption)
        self.clock_label = QLabel(datetime.now().strftime("%H:%M:%S"))
        self.clock_label.setProperty("role", "value")
        time_column.addWidget(self.clock_label)
        row.addLayout(time_column)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setProperty("role", "ghost")
        row.addWidget(self.settings_btn)

        self.about_btn = QPushButton("About")
        self.about_btn.setProperty("role", "ghost")
        row.addWidget(self.about_btn)

        card.body.addLayout(row)
        return card

    def _build_banner(self) -> QWidget:
        self.banner = QFrame()
        self.banner.setProperty("role", "banner")
        layout = QHBoxLayout(self.banner)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)
        icon = QLabel("\u26a0")
        icon.setStyleSheet(f"color: {COLORS['warn']}; font-size: 14px;")
        layout.addWidget(icon)
        self.banner_label = QLabel()
        self.banner_label.setWordWrap(True)
        self.banner_label.setStyleSheet(f"color: {COLORS['warn']}; font-size: 11px;")
        layout.addWidget(self.banner_label, 1)
        dismiss = QPushButton("Dismiss")
        dismiss.setProperty("role", "ghost")
        dismiss.setFixedHeight(24)
        dismiss.setStyleSheet("font-size: 10px; padding: 2px 8px;")
        dismiss.clicked.connect(self.banner.hide)
        layout.addWidget(dismiss)
        self.banner.hide()
        return self.banner

    def _build_left_column(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(398)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(12)

        self.asset_selector = AssetSelector(self.config.signals.asset)
        layout.addWidget(self.asset_selector)

        self.expiration_selector = ExpirationSelector(
            self.config.signals.scanning_mode, self.config.signals.expirations
        )
        layout.addWidget(self.expiration_selector)

        self.capture_panel = CapturePanel(self.config.capture.target_fps)
        self.capture_panel.set_region(self.config.capture.region)
        layout.addWidget(self.capture_panel)
        layout.addStretch(1)

        scroll.setWidget(container)
        return scroll

    def _build_center_column(self) -> QWidget:
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        preview_card = Card("Live capture")
        raw_badge = QLabel("RAW SCREEN PIXELS")
        raw_badge.setProperty("role", "tiny")
        raw_badge.setStyleSheet(f"color: {COLORS['accent_dim']}; font-size: 9px;")
        preview_card.add_header_widget(raw_badge)

        self.snapshot_btn = QPushButton("Refresh screenshot")
        self.snapshot_btn.setProperty("role", "ghost")
        self.snapshot_btn.setFixedHeight(24)
        self.snapshot_btn.setStyleSheet("font-size: 10px; padding: 2px 9px;")
        self.snapshot_btn.setToolTip(
            "Capture one frame of the selected region and save it as a PNG for verification."
        )
        self.snapshot_btn.clicked.connect(lambda: self._take_snapshot(auto=False))
        preview_card.add_header_widget(self.snapshot_btn)

        self.preview = PreviewWidget()
        preview_card.body.addWidget(self.preview, 1)
        splitter.addWidget(preview_card)

        chart_card = Card("Reconstructed chart")
        chart_badge = QLabel("PHASE 3")
        chart_badge.setProperty("role", "tiny")
        chart_badge.setStyleSheet(f"color: {COLORS['accent_dim']}; font-size: 9px;")
        chart_card.add_header_widget(chart_badge)

        self.match_label = QLabel("not compared")
        self.match_label.setProperty("role", "tiny")
        self.match_label.setStyleSheet(f"color: {COLORS['faint']}; font-size: 9px;")
        chart_card.add_header_widget(self.match_label)

        self.compare_box = QCheckBox("Compare pixels")
        self.compare_box.setStyleSheet("font-size: 10px; color: #9CAFC1;")
        self.compare_box.setToolTip(
            "Draw the reconstructed candles over the source pixels at reduced "
            "opacity to inspect alignment."
        )
        chart_card.add_header_widget(self.compare_box)

        self.chart_view = ChartView()
        chart_card.body.addWidget(self.chart_view, 1)
        splitter.addWidget(chart_card)

        self.log_panel = LogPanel()
        splitter.addWidget(self.log_panel)

        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 2)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([420, 230, 150])
        return splitter

    def _build_right_column(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(392)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(12)

        self.vision_panel = VisionPanel()
        layout.addWidget(self.vision_panel, 0)

        self.observation_panel = ObservationPanel(
            self.config.analysis.store_observations
        )
        layout.addWidget(self.observation_panel, 0)

        self.technical_panel = TechnicalPanel()
        layout.addWidget(self.technical_panel, 0)

        self.signal_panel = SignalPanel()
        layout.addWidget(self.signal_panel, 1)

        self.signal_history_panel = SignalHistoryPanel()
        layout.addWidget(self.signal_history_panel, 1)
        layout.addStretch(0)

        scroll.setWidget(column)
        return scroll

    @staticmethod
    def _vertical_rule() -> QFrame:
        rule = QFrame()
        rule.setFixedSize(1, 34)
        rule.setStyleSheet("background-color: #1B2835; border: none;")
        return rule

    def _connect_signals(self) -> None:
        self.asset_selector.assetChanged.connect(self._on_asset_changed)
        self.expiration_selector.selectionChanged.connect(self._on_expiration_changed)
        self.settings_btn.clicked.connect(self._open_settings)
        self.about_btn.clicked.connect(self._open_about)

        self.capture_panel.startRequested.connect(self._start_capture)
        self.capture_panel.pauseRequested.connect(self._toggle_pause)
        self.capture_panel.stopRequested.connect(lambda: self._stop_capture(user=True))
        self.capture_panel.selectRegionRequested.connect(self._select_region)
        self.capture_panel.useWindowRequested.connect(self._use_window_bounds)
        self.capture_panel.refreshWindowsRequested.connect(self._refresh_windows)
        self.capture_panel.windowSelectionChanged.connect(
            self._on_window_selection_changed
        )
        self.capture_panel.fpsChanged.connect(self._on_fps_changed)
        
        # On-demand scan button connection
        self.capture_panel.scanRequested.connect(self._execute_scan)

        self.vision_panel.enabledToggled.connect(self._on_vision_enabled)
        self.vision_panel.overlayToggled.connect(self._on_overlay_toggled)
        self.vision_panel.calibrateRequested.connect(self._open_calibration)
        self.vision_panel.clearCalibrationRequested.connect(self._clear_calibration)
        self.compare_box.toggled.connect(self._on_compare_toggled)
        self.observation_panel.storeToggled.connect(self._on_store_toggled)

    def _install_log_bridge(self) -> None:
        self._log_handler = QtLogHandler(logging.INFO)
        self._log_handler.emitter.message.connect(self.log_panel.append)
        logging.getLogger().addHandler(self._log_handler)

    def _sync_from_config(self) -> None:
        signals = self.config.signals
        self.capture_panel.set_region(self.config.capture.region)
        self.capture_panel.set_fps(self.config.capture.target_fps)
        self.asset_selector.set_asset(signals.asset)
        self.expiration_selector.set_selection(
            signals.scanning_mode, signals.expirations
        )
        self.asset_label.setText(_elide(signals.asset, 24))
        self.asset_label.setToolTip(signals.asset)
        self.signal_panel.set_focus(signals.scanning_mode, signals.expirations)
        self._evaluate_signal()
        analysis = self.config.analysis
        self.vision_panel.set_controls(
            enabled=analysis.enabled, overlay=analysis.show_overlay
        )
        self.compare_box.blockSignals(True)
        self.compare_box.setChecked(bool(analysis.compare_pixels))
        self.compare_box.blockSignals(False)
        self.chart_view.set_compare(bool(analysis.compare_pixels))
        self.observation_panel.set_store_enabled(analysis.store_observations)
        self.observation_panel.set_store_path(self.observations.path)
        self.observation_panel.begin_session(self._session_id, self.observations.path)
        self.vision_panel.update_analysis(
            None,
            calibration_stale=self._calibration_stale(),
            calibrated=analysis.calibrated,
        )

    @staticmethod
    def _new_session_id() -> str:
        return datetime.now().strftime("%Y%m%d-%H%M%S")

    # ------------------------------------------------------------------
    # Environment / windows
    # ------------------------------------------------------------------
    def _probe_environment(self) -> None:
        support, support_note = enumeration_support()
        self._env = probe_environment()
        self.capture_panel.set_environment(self._env, support_note)

        log.info(
            "Capture backend: %s | session=%s | monitors=%d | capture_ok=%s",
            self._env.backend,
            self._env.session_type,
            self._env.monitor_count,
            self._env.capture_ok,
        )
        if not support:
            log.warning(support_note)
        if self._env.capture_ok:
            log.info(self._env.detail or "Capture backend ready.")
        else:
            log.error("Capture unavailable: %s", self._env.detail)
        for warning in self._env.warnings:
            log.warning(warning)

        show_banner = (not self._env.capture_ok) or bool(self._env.warnings)
        if show_banner:
            parts = []
            if not self._env.capture_ok:
                parts.append(self._env.detail)
            elif self._env.warning_text():
                parts.append(self._env.warning_text())
            if self._env.warning_text() and self._env.warning_text() not in parts:
                parts.append(self._env.warning_text())
            if not support:
                parts.append(support_note)
            self.banner_label.setText(" ".join(part for part in parts if part))
            self.banner.show()

    def _refresh_windows(self) -> None:
        _support, note = enumeration_support()
        self._windows = list_windows()
        self.capture_panel.set_windows(self._windows, self.config.capture.window_handle)
        brave = brave_candidates(self._windows)
        if self._windows:
            log.info(
                "Windows detected: %d total, %d Brave", len(self._windows), len(brave)
            )
        else:
            log.warning("No top-level windows detected. %s", note)
        self._refresh_brave_status()
        selected = self.capture_panel.selected_window()
        if selected is not None:
            self._on_window_selection_changed(save=False)

    def _refresh_brave_status(self) -> None:
        selected = self.capture_panel.selected_window()
        if selected is not None and is_brave_window(selected):
            if selected.is_minimized:
                self.brave_chip.set_status("Brave \u00b7 minimized", COLORS["warn"])
            else:
                self.brave_chip.set_status("Brave \u00b7 selected", COLORS["bull"])
            return
        brave = brave_candidates(self._windows)
        if brave:
            self.brave_chip.set_status(
                f"Brave \u00b7 {len(brave)} found", COLORS["accent"]
            )
        else:
            self.brave_chip.set_status("Brave \u00b7 not found", COLORS["warn"])

    def _on_window_selection_changed(self, save: bool = True) -> None:
        window = self.capture_panel.selected_window()
        if window is None:
            return
        self.config.capture.window_handle = window.handle
        self.config.capture.window_title = window.title
        if save:
            self._schedule_save()
        self.capture_panel.window_combo.setToolTip(
            f"{window.title}\n{window.process_name} (pid {window.pid})\n"
            f"client: {format_region(window.client_rect)}\n"
            f"window: {format_region(window.rect)}"
        )
        if window.is_minimized:
            log.warning("Selected window is minimized and cannot be captured.")
        self._refresh_brave_status()

    # ------------------------------------------------------------------
    # Region and snapshots
    # ------------------------------------------------------------------
    def _apply_region(self, region: dict[str, int], source: str) -> None:
        parsed = coerce_region(region)
        if parsed is None:
            raise ValueError("The selected region is too small or invalid.")
        self.config.capture.region = parsed
        self.config.capture.source = source
        self.capture_panel.set_region(parsed)
        self._schedule_save()
        self._analysis = None
        self._reset_chart()
        self.preview.clear_overlay()
        analysis = self.config.analysis
        self.vision_panel.update_analysis(
            None,
            calibration_stale=self._calibration_stale(),
            calibrated=analysis.calibrated,
        )
        log.info("Capture region: %s (%s)", format_region(parsed), source)
        if analysis.calibrated:
            log.info(
                "Price calibration belongs to the previous region; recalibrate "
                "when the chart is detected again."
            )

    def _use_window_bounds(self) -> None:
        if self._is_capturing():
            QMessageBox.information(
                self,
                "Stop scanning first",
                "Stop the capture engine before changing the region.",
            )
            return
        window = self.capture_panel.selected_window()
        if window is None:
            QMessageBox.information(
                self,
                "No window selected",
                "Select a Brave window first, or draw the chart region manually.",
            )
            return
        if window.is_minimized:
            QMessageBox.warning(
                self,
                "Window is minimized",
                "Restore the Brave window before using its bounds.",
            )
            return
        region = coerce_region(window.capture_rect)
        if region is None:
            QMessageBox.warning(
                self, "Invalid window bounds", "The window has no usable area."
            )
            return
        self._apply_region(region, "window")
        self.config.capture.window_handle = window.handle
        self.config.capture.window_title = window.title
        self._schedule_save()

    def _select_region(self) -> None:
        if self._is_capturing():
            QMessageBox.information(
                self,
                "Stop scanning first",
                "Stop the capture engine before changing the region.",
            )
            return
        if self._env is None or not self._env.monitors:
            QMessageBox.warning(
                self,
                "Screen capture unavailable",
                (self._env.detail if self._env else "")
                or "No monitor was detected. Check screen-capture permissions.",
            )
            return
        virtual = self._env.monitors[0]
        region = {
            "x": int(virtual["left"]),
            "y": int(virtual["top"]),
            "w": int(virtual["width"]),
            "h": int(virtual["height"]),
        }
        # Hide the dashboard so it cannot cover the chart in the snapshot.
        # The frozen desktop image is what the user will drag on.
        was_visible = self.isVisible()
        if was_visible:
            self.hide()
            QApplication.processEvents()
            time.sleep(0.35)
        error: str | None = None
        try:
            packet = screenshot_once(region)
            image = _frame_to_qimage(packet.frame)
        except CaptureError as exc:
            log.error("Could not capture the desktop for region selection: %s", exc)
            error = str(exc)
        except Exception as exc:
            log.exception("Region selection capture failed")
            error = str(exc)
        finally:
            if was_visible:
                self.show()
                self.raise_()
        if error is not None:
            QMessageBox.warning(self, "Screen capture failed", error)
            return

        dialog = RegionSelectorDialog(
            image, QPoint(int(virtual["left"]), int(virtual["top"])), self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = dialog.selected_region()
        if selected is None:
            return
        
        # Validate and suggest optimal region size
        validation_result = self._validate_region_size(selected)
        if validation_result is not None:
            response = QMessageBox.question(
                self,
                "Region Size Suggestion",
                validation_result["message"],
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if response == QMessageBox.StandardButton.Yes and validation_result.get("suggested"):
                selected = validation_result["suggested"]
                log.info("User accepted suggested region: %s", format_region(selected))
        
        try:
            self._apply_region(selected, "region")
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid region", str(exc))
            return
        self._show_region_preview(packet, selected)

    def _show_region_preview(self, packet, region: dict[str, int]) -> None:
        """Preview/save the selected crop from the frozen selection snapshot."""
        offset_x = int(region["x"]) - int(packet.region["x"])
        offset_y = int(region["y"]) - int(packet.region["y"])
        x0 = max(0, offset_x)
        y0 = max(0, offset_y)
        x1 = min(packet.width, offset_x + int(region["w"]))
        y1 = min(packet.height, offset_y + int(region["h"]))
        if x1 <= x0 or y1 <= y0:
            log.warning("Selected region does not overlap the selection snapshot")
            return
        crop = packet.frame[y0:y1, x0:x1]
        image = _frame_to_qimage(crop)
        prompt = f"region preview \u00b7 {x1 - x0} \u00d7 {y1 - y0} px \u00b7 frozen selection snapshot"
        self.preview.set_frame(
            image,
            resolution=f"{x1 - x0} \u00d7 {y1 - y0} px",
            meta=prompt,
        )
        self.preview.set_live(False)
        self.preview.set_stale(False)
        try:
            path = save_frame_png(crop, default_snapshot_path())
            log.info("Region preview saved: %s", path)
            self.statusBar().showMessage(f"Region preview saved: {path}", 6000)
        except CaptureError as exc:
            log.warning("Region preview could not be saved: %s", exc)

    def _scanner_overlaps(self, region: dict[str, int]) -> bool:
        """True when this visible dashboard window covers part of the region."""
        if sys.platform != "win32" or not self.isVisible():
            return False
        own_rect = window_screen_rect(int(self.winId()))
        return bool(own_rect is not None and regions_intersect(own_rect, region))
    
    def _validate_region_size(self, region: dict[str, int]) -> dict | None:
        """Validate region size and suggest optimal dimensions if needed.
        
        Returns:
            None if region is optimal
            Dict with 'message' and optional 'suggested' region if needs adjustment
        """
        width = region["w"]
        height = region["h"]
        
        # Optimal dimensions for chart detection
        OPTIMAL_MIN_WIDTH = 500
        OPTIMAL_MAX_WIDTH = 800
        OPTIMAL_MIN_HEIGHT = 350
        OPTIMAL_MAX_HEIGHT = 550
        
        # Check if region is too large
        if width > OPTIMAL_MAX_WIDTH or height > OPTIMAL_MAX_HEIGHT:
            # Calculate suggested region (crop from right/bottom to optimal size)
            suggested_width = min(width, OPTIMAL_MAX_WIDTH)
            suggested_height = min(height, OPTIMAL_MAX_HEIGHT)
            
            # Crop from the right side (to exclude price ladder on Pocket Option)
            suggested_x = region["x"] + (width - suggested_width)
            suggested_y = region["y"]
            
            suggested = {
                "x": suggested_x,
                "y": suggested_y,
                "w": suggested_width,
                "h": suggested_height,
            }
            
            message = (
                f"⚠️ Your selected region is {width} × {height} px, which may include "
                f"unwanted elements like price ladders or indicators.\n\n"
                f"Recommended: {suggested_width} × {suggested_height} px\n"
                f"(captures ~15-20 recent candles for optimal detection)\n\n"
                f"Would you like to use the recommended size?\n\n"
                f"💡 Tip: Smaller regions with just candles = better data quality!"
            )
            
            return {
                "message": message,
                "suggested": suggested,
            }
        
        # Check if region is too small
        if width < OPTIMAL_MIN_WIDTH or height < OPTIMAL_MIN_HEIGHT:
            message = (
                f"⚠️ Your selected region is {width} × {height} px, which is too small.\n\n"
                f"Minimum recommended: {OPTIMAL_MIN_WIDTH} × {OPTIMAL_MIN_HEIGHT} px\n"
                f"(needs at least 10 candles for reliable analysis)\n\n"
                f"Please select a larger region."
            )
            
            return {
                "message": message,
                "suggested": None,  # Can't auto-suggest enlargement
            }
        
        # Region size is optimal
        return None

    def _take_snapshot(self, auto: bool = False) -> None:
        region = self.config.capture.region
        if not region:
            if not auto:
                QMessageBox.information(
                    self,
                    "No region selected",
                    "Select a Brave window and use its bounds, or draw the chart region manually.",
                )
            return
        overlap = self._scanner_overlaps(region)
        if overlap:
            self.hide()
            QApplication.processEvents()
            time.sleep(0.35)
        error: str | None = None
        try:
            started = time.perf_counter()
            packet = screenshot_once(region)
            image = _frame_to_qimage(packet.frame)
            self._processing_ms = (
                time.perf_counter() - started
            ) * 1000.0 - packet.capture_ms
            self._processing_ms = max(0.0, self._processing_ms)
        except CaptureError as exc:
            log.error("Snapshot failed: %s", exc)
            error = str(exc)
        except Exception as exc:
            log.exception("Snapshot conversion failed")
            error = str(exc)
        finally:
            if overlap:
                self.show()
                self.raise_()

        if error is not None:
            if not auto:
                QMessageBox.warning(self, "Screenshot failed", error)
            return

        stamp = packet.wall_time.astimezone().strftime("%H:%M:%S.%f")[:-3]
        self.preview.set_frame(
            image,
            resolution=f"{packet.width} \u00d7 {packet.height} px",
            meta=(
                f"single frame \u00b7 {stamp} local \u00b7 grab {packet.capture_ms:.1f} ms "
                f"\u00b7 process {self._processing_ms:.1f} ms"
            ),
        )
        self.preview.set_live(self._is_capturing())
        self.preview.set_stale(False, 0.0)

        try:
            path = save_frame_png(packet.frame, default_snapshot_path())
            log.info("Snapshot saved: %s", path)
            self.statusBar().showMessage(f"Snapshot saved: {path}", 7000)
        except CaptureError as exc:
            log.warning("Snapshot captured but could not be saved: %s", exc)
            self.statusBar().showMessage("Snapshot captured (save failed)", 5000)

    # ------------------------------------------------------------------
    # Capture lifecycle
    # ------------------------------------------------------------------
    def _is_capturing(self) -> bool:
        return (
            self._worker is not None
            and self._worker.isRunning()
            and self._worker.state in ("RUNNING", "PAUSED", "STARTING")
        )

    def _cleanup_worker(self) -> None:
        worker = self._worker
        if worker is None:
            return
        if worker.isRunning():
            worker.stop()
            worker.wait(2000)
        worker.deleteLater()
        self._worker = None

    def _start_capture(self) -> None:
        if self._is_capturing():
            return
        self._cleanup_worker()

        region = self.config.capture.region
        if region is None:
            window = self.capture_panel.selected_window()
            if window is not None and window.is_minimized:
                QMessageBox.warning(
                    self,
                    "Window is minimized",
                    "Restore the selected Brave window, or draw the chart region manually.",
                )
                return
            if window is not None:
                region = coerce_region(window.capture_rect)
                if region is not None:
                    self._apply_region(region, "window")
            if region is None:
                QMessageBox.information(
                    self,
                    "Choose a capture source",
                    "Select a Brave window and press \u201cUse window bounds\u201d, or draw "
                    "the chart region manually with \u201cSelect region\u2026\u201d.",
                )
                return

        if (
            self._env is not None
            and self._env.virtual_bounds is not None
            and not region_within(region, self._env.virtual_bounds)
        ):
            QMessageBox.warning(
                self,
                "Region outside the screen",
                "The saved region lies outside the current virtual screen. "
                "Re-select the chart region.",
            )
            return

        if self.isVisible() and sys.platform == "win32":
            own_rect = window_screen_rect(int(self.winId()))
            if own_rect is not None and regions_intersect(own_rect, region):
                log.info(
                    "Dashboard overlaps chart region %s, will auto-minimize after capture starts",
                    format_region(own_rect),
                )
                # Show informational message but don't block - we'll auto-minimize
                QMessageBox.information(
                    self,
                    "Dashboard will minimize",
                    "The scanner will start and this window will automatically minimize, "
                    "leaving only the compact signal widget visible.\n\n"
                    "Click OK to continue.",
                )
                # Don't return - let capture start and auto-minimize will handle it

        fps = self.capture_panel.fps()
        try:
            worker = CaptureWorker(region, fps, self)
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot start capture", str(exc))
            return

        worker.frame_ready.connect(self._on_frame)
        worker.stats_ready.connect(self._on_stats)
        worker.error.connect(self._on_capture_error)
        worker.state_changed.connect(self._on_capture_state)
        worker.finished.connect(self._on_worker_finished)

        self._worker = worker
        self._stats = None
        self._paused = False
        self._capture_error_shown = False
        self._last_packet = None
        self._processing_ms = 0.0
        self._analysis = None
        self._analysis_suppressed = None
        self._reset_chart()
        self.preview.clear_overlay()
        self.vision_panel.update_analysis(
            None,
            calibration_stale=self._calibration_stale(),
            calibrated=self.config.analysis.calibrated,
        )

        self.preview.set_live(False)
        self.preview.set_stale(False)
        self.capture_panel.set_running(True, paused=False)
        self.capture_panel.reset_stats()
        self.capture_chip.set_status("Starting", COLORS["info"])

        self._begin_session()
        worker.start()
        log.info(
            "Capture started: %s target %d FPS (%s) \u00b7 session %s",
            format_region(region),
            fps,
            self.config.signals.asset,
            self._session_id,
        )
        
        # Show compact floating widget and minimize main dashboard
        self._show_compact_widget()
        QTimer.singleShot(500, self.showMinimized)

    def _toggle_pause(self) -> None:
        worker = self._worker
        if worker is None or not worker.isRunning():
            return
        self._paused = not self._paused
        if self._paused:
            worker.pause()
            self.capture_panel.set_running(True, paused=True)
            self.capture_chip.set_status("Paused", COLORS["warn"])
            log.info("Capture paused")
        else:
            worker.resume()
            self.capture_panel.set_running(True, paused=False)
            self.capture_chip.set_status("Live", COLORS["bull"])
            log.info("Capture resumed")

    def _stop_capture(self, user: bool = True) -> None:
        worker = self._worker
        if worker is None:
            return
        worker.stop()
        if not worker.wait(3000):
            log.warning("Capture thread did not stop within 3 seconds")
        else:
            worker.deleteLater()
            self._worker = None
        self._paused = False
        self._stats = None
        self._last_packet = None
        self._analysis = None
        self._analysis_suppressed = None
        self._analysis_worker.clear()
        self._reset_chart()
        self.preview.clear_overlay()
        self.vision_panel.update_analysis(
            None,
            calibration_stale=self._calibration_stale(),
            calibrated=self.config.analysis.calibrated,
        )
        self.capture_panel.set_running(False)
        self.capture_panel.reset_stats()
        self.preview.set_live(False)
        self.preview.set_stale(False)
        self.capture_chip.set_status("Stopped", COLORS["faint"])
        self.observation_panel.set_notice(
            f"Capture stopped \u00b7 {self._stored_count} observation(s) stored "
            "this session",
            "muted",
        )
        if user:
            log.info("Capture stopped")
        
        # Hide compact floating widget when capture stops
        self._hide_compact_widget()

    # ------------------------------------------------------------------
    # On-Demand Snapshot Scanning (replaces continuous capture)
    # ------------------------------------------------------------------
    def _execute_scan(self) -> None:
        """Execute a single on-demand scan."""
        if self._scan_in_progress:
            QMessageBox.information(
                self,
                "Scan In Progress",
                "Please wait for the current scan to complete."
            )
            return

        region = self.config.capture.region
        if region is None:
            QMessageBox.information(
                self,
                "Select Region",
                "Select a capture region first using 'Select region...' or 'Use window bounds'."
            )
            return

        # Mark scan as in progress
        self._scan_in_progress = True
        
        # Update UI
        self.statusBar().showMessage("Starting scan...")
        
        # Show compact widget if configured
        if not self._compact_widget or not self._compact_widget.isVisible():
            self._show_compact_widget()
        
        # Start scan
        from vision.snapshot_scanner import ScanState, ScanResult
        
        success = self._scan_manager.start_scan(
            region=region,
            calibration_spec=self._get_calibration_spec(),
            burst_size=4,
            progress_callback=self._on_scan_progress,
            completion_callback=self._on_scan_completed,
            error_callback=self._on_scan_error,
        )
        
        if not success:
            self._scan_in_progress = False
            QMessageBox.warning(
                self,
                "Scan Failed",
                "Failed to start scan. Another scan may be in progress."
            )

    def _get_calibration_spec(self):
        """Get current calibration specification for scan."""
        from analysis.pipeline import CalibrationSpec
        
        cal = self.config.analysis
        if cal.price_top is None or cal.price_bottom is None:
            return None
        
        frame_size = None
        if self._analysis is not None and self._analysis.frame_size:
            frame_size = self._analysis.frame_size
        
        return CalibrationSpec(
            price_top=cal.price_top,
            price_bottom=cal.price_bottom,
            top_fraction=cal.top_fraction,
            bottom_fraction=cal.bottom_fraction,
            expected_size=frame_size,
        )

    def _on_scan_progress(self, state) -> None:
        """Handle scan progress updates."""
        # Update status bar
        self.statusBar().showMessage(f"{state.message} ({state.progress}%)")
        
        # Update compact widget if visible
        if self._compact_widget and self._compact_widget.isVisible():
            # Show scanning state in compact widget
            pass  # Compact widget will show scanning indicator

    def _on_scan_completed(self, result) -> None:
        """Handle scan completion."""
        self._scan_in_progress = False
        
        # Update analysis from scan result
        if result.analysis:
            self._analysis = result.analysis
            self._analysis_suppressed = result.analysis.suppressed
            
            # Update vision panel
            self.vision_panel.update_analysis(
                result.analysis,
                calibration_stale=self._calibration_stale(),
                calibrated=self.config.analysis.calibrated,
            )
            
            # Update chart view
            if result.analysis.series and result.analysis.series.candles:
                self._update_chart_from_analysis(result.analysis)
        
        # Update quality assessment
        if result.quality:
            self._data_quality = result.quality
        
        # Run technical analysis if we have good data
        if result.analysis and not result.analysis.suppressed:
            self._run_technical_analysis(result.analysis)
        
        # Update status
        duration_s = result.scan_duration_ms / 1000.0
        self.statusBar().showMessage(
            f"Scan completed: {result.signal} "
            f"(confidence: {result.confidence:.1f}%) in {duration_s:.1f}s",
            5000  # Show for 5 seconds
        )
        
        # Update compact widget
        if self._compact_widget and self._compact_widget.isVisible():
            self._update_compact_widget()
        
        log.info(
            "Scan completed: signal=%s, confidence=%.1f, duration=%.0fms, frames=%d",
            result.signal,
            result.confidence,
            result.scan_duration_ms,
            result.frames_used,
        )

    def _on_scan_error(self, error: str) -> None:
        """Handle scan error."""
        self._scan_in_progress = False
        
        # Show error
        QMessageBox.warning(
            self,
            "Scan Failed",
            f"Scan failed: {error}\n\n"
            "Make sure the Brave window is visible and the chart is stable."
        )
        
        self.statusBar().showMessage(f"Scan failed: {error}", 5000)
        log.error("Scan failed: %s", error)

    def _run_technical_analysis(self, analysis) -> None:
        """Run technical analysis on scan result."""
        if analysis is None or analysis.suppressed:
            return
        
        try:
            self._technical = analyze_technical(analysis)
            
            # Update signal assessment
            self._update_signal_assessment()
            
        except Exception as exc:
            log.exception("Technical analysis failed")

    def _update_chart_from_analysis(self, analysis) -> None:
        """Update chart view from analysis."""
        try:
            # Update chart view with reconstructed candles
            if hasattr(self, 'chart_view') and analysis.series.candles:
                # Chart update logic here
                pass
        except Exception as exc:
            log.exception("Chart update failed")

    def _update_signal_assessment(self) -> None:
        """Update signal assessment from technical analysis."""
        if self._technical is None or self._analysis is None:
            return
        
        try:
            # Create observation for signal assessment
            from analysis.observations import build_observation
            
            obs = build_observation(
                analysis=self._analysis,
                technical=self._technical,
                recon=None,
                tracker=self._tracker,
            )
            
            if obs is not None:
                # Assess signal
                self._signal_assessment = self._signal_engine.assess(
                    observation=obs,
                    config=self.config.signals,
                    data_quality=self._data_quality,
                )
                
                # Update signal panel
                if hasattr(self, 'signal_panel'):
                    self.signal_panel.update_assessment(self._signal_assessment)
                
                # Update compact widget
                if self._compact_widget:
                    self._update_compact_widget()
                    
        except Exception as exc:
            log.exception("Signal assessment failed")

    # ------------------------------------------------------------------
    # Compact floating widget
    # ------------------------------------------------------------------
    def _show_compact_widget(self) -> None:
        """Show the compact floating signal widget."""
        if self._compact_widget is None:
            self._compact_widget = CompactSignalWidget()
            self._compact_widget.openDashboardRequested.connect(self._restore_dashboard)
            self._compact_widget.closeRequested.connect(self._hide_compact_widget)
        
        # Position it in the top-right corner of the screen
        screen = self.screen()
        if screen is not None:
            screen_rect = screen.availableGeometry()
            x = screen_rect.right() - self._compact_widget.width() - 20
            y = screen_rect.top() + 20
            self._compact_widget.move(x, y)
        
        self._compact_widget.show()
        self._update_compact_widget()
        log.info("Compact signal widget shown")
    
    def _hide_compact_widget(self) -> None:
        """Hide the compact floating signal widget."""
        if self._compact_widget is not None:
            self._compact_widget.hide()
            self._compact_widget.deleteLater()
            self._compact_widget = None
            log.info("Compact signal widget hidden")
    
    def _update_compact_widget(self) -> None:
        """Update the compact widget with current signal and metrics."""
        if self._compact_widget is None or not self._compact_widget.isVisible():
            return
        
        # Update signal
        self._compact_widget.set_signal(
            self._signal_assessment,
            asset=self.config.signals.asset,
        )
        
        # Update metrics
        data_quality = self._data_quality.score if self._data_quality is not None else 0.0
        fps = self._stats.measured_fps if self._stats is not None else 0.0
        
        # Determine detection status from chart bounds
        detection_status = "missing"
        if self._analysis is not None and self._analysis.bounds is not None:
            confidence = self._analysis.bounds.confidence
            if confidence >= 0.70:
                detection_status = "success"
            elif confidence >= 0.30:
                detection_status = "partial"
        
        self._compact_widget.set_metrics(
            data_quality=data_quality,
            capture_fps=fps,
            detection_status=detection_status,
        )
    
    def _restore_dashboard(self) -> None:
        """Restore the main dashboard window from minimized state."""
        self.showNormal()
        self.raise_()
        self.activateWindow()
        log.info("Dashboard restored from compact widget")

    # ------------------------------------------------------------------
    # Capture callbacks
    # ------------------------------------------------------------------
    def _on_frame(self, packet) -> None:
        started = time.perf_counter()
        try:
            image = _frame_to_qimage(packet.frame)
        except Exception:
            log.exception("Could not convert captured frame for display")
            return
        self._last_packet = packet
        self._processing_ms = (time.perf_counter() - started) * 1000.0

        local_time = packet.wall_time.astimezone().strftime("%H:%M:%S.%f")[:-3]
        
        # Phase 8+ enhancement: Pass FPS and latency metrics to preview
        fps = self._stats.measured_fps if self._stats is not None else 0.0
        self.preview.set_frame(
            image,
            resolution=f"{packet.width} \u00d7 {packet.height} px",
            meta=(
                f"frame {packet.index} \u00b7 {local_time} local \u00b7 "
                f"grab {packet.capture_ms:.1f} ms \u00b7 process {self._processing_ms:.1f} ms"
            ),
            fps=fps,
            capture_latency_ms=packet.capture_ms,
            processing_latency_ms=self._processing_ms,
        )
        self.preview.set_live(True)
        self.preview.set_stale(False, 0.0)

        if self.config.analysis.enabled and self._analysis_worker is not None:
            self._analysis_worker.submit(
                packet.frame,
                self._analysis_spec(),
                self.config.analysis.interval_ms,
                {
                    "frame_index": packet.index,
                    "monotonic_ts": packet.monotonic_ts,
                    "wall_time": packet.wall_time,
                    "region": dict(packet.region),
                    "capture_ms": packet.capture_ms,
                    "stats": self._stats,
                },
            )

    def _analysis_spec(self) -> CalibrationSpec | None:
        cfg = self.config.analysis
        if not cfg.calibrated:
            return None
        region = self.config.capture.region
        if (
            cfg.region is not None
            and region is not None
            and dict(cfg.region) != dict(region)
        ):
            return None
        size = (int(region["w"]), int(region["h"])) if region else None
        return CalibrationSpec(
            price_top=float(cfg.price_top),
            price_bottom=float(cfg.price_bottom),
            top_fraction=float(cfg.top_fraction),
            bottom_fraction=float(cfg.bottom_fraction),
            expected_size=size,
        )

    def _calibration_stale(self) -> bool:
        cfg = self.config.analysis
        region = self.config.capture.region
        if not cfg.calibrated or cfg.region is None or region is None:
            return False
        return dict(cfg.region) != dict(region)

    def _on_analysis(
        self,
        analysis: ChartAnalysis,
        frame=None,
        meta: dict | None = None,
    ) -> None:
        if self._closing or not self.config.analysis.enabled:
            return
        self._analysis = analysis
        self.vision_panel.update_analysis(
            analysis,
            calibration_stale=self._calibration_stale(),
            calibrated=self.config.analysis.calibrated,
        )
        self._refresh_overlay()
        report = self._refresh_reconstruction(analysis, frame)
        self._data_quality = self._record_observation(analysis, report, meta)
        if self._data_quality is not None and self._data_quality.usable:
            snapshot = analyze_technical(
                analysis,
                expirations=self.config.signals.expirations,
            )
            self._technical = snapshot
            if snapshot is None:
                self.technical_panel.set_snapshot(
                    None,
                    status=(
                        f"Quality usable, but only {analysis.candle_count} visible "
                        "candle(s); at least 4 are needed for technical reads"
                    ),
                )
            else:
                self.technical_panel.set_snapshot(snapshot)
        else:
            self._technical = None
            reason = (
                self._data_quality.reasons[0]
                if self._data_quality is not None and self._data_quality.reasons
                else "waiting for a usable, validated chart frame"
            )
            self.technical_panel.set_snapshot(
                None, status=f"Analysis paused \u00b7 {reason}"
            )
        self._last_analyzed_frame_id = (
            int(meta.get("frame_index", 0)) if meta else None
        )
        self._evaluate_signal()
        if self._analysis_suppressed != analysis.suppressed:
            self._analysis_suppressed = analysis.suppressed
            if analysis.suppressed:
                log.info(
                    "Vision analysis suppressed: %s",
                    " \u00b7 ".join(analysis.issues[:2]) or "insufficient evidence",
                )
            else:
                log.info(
                    "Vision analysis active: %d candles, quality %.0f/100, %s",
                    analysis.candle_count,
                    analysis.quality,
                    analysis.calibration_note,
                )

    def _on_analysis_failed(self, message: str) -> None:
        log.warning(message)
        self._reset_chart()
        self.vision_panel.update_analysis(
            None,
            calibration_stale=self._calibration_stale(),
            calibrated=self.config.analysis.calibrated,
        )

    def _refresh_reconstruction(
        self, analysis: ChartAnalysis, frame=None
    ) -> ReconstructionReport | None:
        """Compare extracted candles with the exact frame they came from."""
        report = None
        source = None
        if (
            frame is not None
            and analysis.bounds is not None
            and analysis.series.candles
        ):
            try:
                height, width = frame.shape[:2]
                if analysis.frame_size == (width, height):
                    report = compare_reconstruction(frame, analysis)
                    source = _frame_to_qimage(frame)
            except (ValueError, IndexError) as exc:  # comparison must never break the UI
                log.warning("Reconstruction comparison failed: %s", exc)
        self.chart_view.set_analysis(analysis, report, source)
        if report is None:
            self.match_label.setText("no comparison")
            self.match_label.setToolTip(
                "A source frame is required to compare the reconstruction."
            )
            self.match_label.setStyleSheet(f"color: {COLORS['faint']}; font-size: 9px;")
            return report
        if report.usable:
            color = COLORS["bull"]
        elif report.score >= 55.0:
            color = COLORS["warn"]
        else:
            color = COLORS["danger"]
        suffix = "" if report.usable else " \u00b7 unvalidated"
        self.match_label.setText(f"fit {report.score:.0f}{suffix}")
        self.match_label.setStyleSheet(f"color: {color}; font-size: 9px;")
        self.match_label.setToolTip(
            "Fidelity of the idealized candles against the source pixels.\n"
            "It is a local rendering check, not a profitability estimate.\n\n"
            + report.summary()
            + ("\n" + "\n".join(report.issues) if report.issues else "")
        )
        return report

    # ------------------------------------------------------------------
    # Observations and persistence
    # ------------------------------------------------------------------
    def _begin_session(self) -> None:
        self._session_id = self._new_session_id()
        self._tracker.reset()
        self._last_saved_observation = None
        self._unrecorded_confirmation_logged = False
        self._stored_count = 0
        self._observation_disabled = False
        self.observation_panel.begin_session(self._session_id, self.observations.path)
        if not self.config.analysis.store_observations:
            self.observation_panel.set_notice(
                "Storage off \u00b7 validated frames are measured but not written",
                "muted",
            )
            return
        if not self.observations.initialize():
            self._observation_disabled = True
            self.observation_panel.set_notice(
                f"Storage unavailable \u00b7 {self.observations.last_error}", "danger"
            )
            log.warning(
                "Observation storage disabled for this session: %s",
                self.observations.last_error,
            )
            return
        self.observation_panel.set_notice(
            "Ready \u00b7 validated frames become timestamped observations", "good"
        )

    def _on_store_toggled(self, enabled: bool) -> None:
        self.config.analysis.store_observations = bool(enabled)
        self._tracker.reset()
        if enabled:
            self._observation_disabled = False
            if self.observations.initialize():
                self._stored_count = self.observations.count(self._session_id)
                self.observation_panel.set_stored(self._stored_count)
                self.observation_panel.set_notice(
                    "Storage enabled \u00b7 validated frames will be stored", "good"
                )
            else:
                self._observation_disabled = True
                self.observation_panel.set_notice(
                    f"Storage unavailable \u00b7 {self.observations.last_error}",
                    "danger",
                )
        else:
            self._last_saved_observation = None
            self.observation_panel.set_notice(
                "Storage off \u00b7 no new observations are written", "muted"
            )
        self._schedule_save()
        log.info("Observation storage %s", "enabled" if enabled else "disabled")

    def _record_observation(
        self,
        analysis: ChartAnalysis,
        report: ReconstructionReport | None,
        meta: dict | None,
    ) -> DataQuality:
        """Assess data quality, then store only usable observations."""
        stats = meta.get("stats") if meta else None
        quality = assess_quality(
            analysis,
            report=report,
            stats=stats,
            latency_threshold_ms=self.config.signals.latency_threshold_ms,
        )
        self.observation_panel.set_quality(quality)

        if not quality.usable:
            self._latest_observation = None
            self._latest_observation_saved = False
            self._last_saved_observation = None
            reason = (
                quality.reasons[0]
                if quality.reasons
                else "quality is below the storage gate"
            )
            self.observation_panel.set_notice(f"Not stored \u00b7 {reason}", "warn")
            return quality
        if not self.config.analysis.store_observations:
            self._latest_observation = None
            self._latest_observation_saved = False
            self._last_saved_observation = None
            self.observation_panel.set_notice(
                "Validated, but observation storage is off", "muted"
            )
            return quality
        if self._observation_disabled:
            self._latest_observation = None
            self._latest_observation_saved = False
            self._last_saved_observation = None
            self.observation_panel.set_notice(
                "Validated, but storage is unavailable this session \u00b7 "
                "capture continues",
                "danger",
            )
            return quality

        captured_at = (
            meta.get("wall_time")
            if meta and meta.get("wall_time") is not None
            else datetime.now(UTC)
        )
        observation = build_observation(
            analysis,
            session_id=self._session_id,
            captured_at=captured_at,
            quality=quality,
            report=report,
            frame_index=int(meta.get("frame_index", 0)) if meta else 0,
            monotonic_ts=float(meta.get("monotonic_ts", 0.0)) if meta else 0.0,
            region=meta.get("region") if meta else None,
        )
        self._latest_observation = observation
        self._latest_observation_saved = False
        annotated, duplicate = self._tracker.observe(observation)
        if duplicate:
            self._latest_observation = annotated
            self._latest_observation_saved = False
            self.observation_panel.update_observation(
                annotated,
                stored_count=self._stored_count,
                saved=False,
                duplicate=True,
            )
            return quality

        saved = self.observations.save(annotated)
        self._latest_observation = annotated
        self._latest_observation_saved = saved
        if saved:
            self._latest_observation = annotated
            self._latest_observation_saved = True
            self._last_saved_observation = annotated
            self._stored_count += 1
            self.observation_panel.update_observation(
                annotated,
                stored_count=self._stored_count,
                saved=True,
                duplicate=False,
            )
            self._resolve_signal_history()
            return quality

        self._last_saved_observation = None
        error = self.observations.last_error
        if error:
            self._observation_disabled = True
            self.observation_panel.set_notice(
                f"Storage failed \u00b7 {error} \u00b7 capture continues", "danger"
            )
            log.warning("Observation persistence disabled for this session: %s", error)
        self.observation_panel.update_observation(
            annotated,
            stored_count=self._stored_count,
            saved=False,
            duplicate=False,
        )
        return quality

    def _initialize_signal_history(self) -> None:
        if self.signal_history.initialize():
            self._history_disabled = False
            return
        self._history_disabled = True
        self.signal_history_panel.summary.setText(
            f"History unavailable · {self.signal_history.last_error}"
        )
        log.warning(
            "Signal history disabled for this session: %s",
            self.signal_history.last_error,
        )

    def _refresh_signal_history(self) -> None:
        if self._closing or self._history_disabled or not self.signal_history.available:
            return
        try:
            self.signal_history_panel.update_history(self.signal_history.all_events())
        except (sqlite3.Error, RuntimeError, OSError) as exc:
            self._history_disabled = True
            self.signal_history_panel.summary.setText(f"History unavailable · {exc}")
            log.warning("Could not refresh signal history: %s", exc)

    def _reset_chart(self) -> None:
        self._latest_observation = None
        self._latest_observation_saved = False
        self._last_saved_observation = None
        self.chart_view.clear()
        self.match_label.setText("not compared")
        self.match_label.setStyleSheet(f"color: {COLORS['faint']}; font-size: 9px;")
        self.match_label.setToolTip("")
        self.observation_panel.reset_frame()
        self.technical_panel.set_snapshot(None)
        self._technical = None
        self._data_quality = None
        self._tracker.reset()
        self._reset_signal()

    def _reset_signal(self) -> None:
        self._record_lifecycle_transition("INVALIDATED")
        self._signal_engine.reset()
        self._signal_assessment = None
        self._last_recorded_signal_id = None
        self._last_recorded_entry_price = None
        self._unrecorded_confirmation_logged = False
        self._last_analyzed_frame_id = None
        self.signal_panel.update_signal(None)

    def _evaluate_signal(self) -> None:
        if self._closing:
            return
        processing_ms = self._processing_ms
        if self._analysis is not None:
            processing_ms += self._analysis.analysis_ms
        previous = self._signal_assessment
        assessment = self._signal_engine.evaluate(
            technical=self._technical,
            quality=self._data_quality,
            stats=self._stats,
            processing_ms=processing_ms,
            signals=self.config.signals,
            now=time.monotonic(),
            frame_id=self._last_analyzed_frame_id,
        )
        if previous is not None and self._last_recorded_signal_id is not None:
            if assessment.state == EXPIRED:
                self._record_lifecycle_transition("EXPIRED")
                self._resolve_signal_history()
            elif (
                assessment.state != CONFIRMED
                or assessment.direction != previous.direction
            ):
                self._record_lifecycle_transition("INVALIDATED")
        self._signal_assessment = assessment
        if assessment.state == CONFIRMED:
            self._record_confirmed_signal(assessment)
        else:
            self._unrecorded_confirmation_logged = False
        self.signal_panel.update_signal(assessment)
        
        # Update compact floating widget if visible
        self._update_compact_widget()

    def _disable_signal_history(self, error: str) -> None:
        self._history_disabled = True
        self.signal_history_panel.summary.setText(f"History unavailable · {error}")
        log.warning("Signal history disabled for this session: %s", error)

    def _record_lifecycle_transition(self, status: str) -> None:
        signal_id = self._last_recorded_signal_id
        if signal_id is None or self._history_disabled:
            return
        note = (
            "Advisory expiration elapsed. Awaiting a later eligible calibrated snapshot."
            if status == "EXPIRED"
            else "Advisory was invalidated or reset before its expiry."
        )
        updated = self.signal_history.transition(
            signal_id, status=status, resolution_note=note
        )
        self._last_recorded_signal_id = None
        self._last_recorded_entry_price = None
        if updated:
            self._refresh_signal_history()
        elif self.signal_history.last_error:
            self._disable_signal_history(self.signal_history.last_error)

    def _record_confirmed_signal(self, assessment: SignalAssessment) -> None:
        if self._history_disabled or assessment.expiration is None:
            return
        if self._last_recorded_signal_id is not None:
            return
        entry_observation = None
        if self._latest_observation is not None and self._latest_observation_saved:
            entry_observation = self._latest_observation
        elif (
            self._latest_observation is not None
            and self._last_saved_observation is not None
            and self._last_saved_observation.region == self._latest_observation.region
            and self._last_saved_observation.calibration
            == self._latest_observation.calibration
        ):
            entry_observation = self._last_saved_observation
        if self._latest_observation is None or entry_observation is None:
            if not self._unrecorded_confirmation_logged:
                self._unrecorded_confirmation_logged = True
                log.info(
                    "Confirmed advisory not recorded: no saved observation is available for the entry snapshot."
                )
            return
        self._unrecorded_confirmation_logged = False
        captured_at = self._latest_observation.captured_at
        expires_at = captured_at + timedelta(seconds=assessment.expiration)
        region = entry_observation.region
        calibration = (
            entry_observation.calibration if entry_observation.calibrated else None
        )
        context = context_fingerprint(
            asset=self.config.signals.asset,
            capture_region=region,
            calibration=calibration or {},
        )
        entry_price = None
        entry_observation_id = getattr(entry_observation, "observation_id", None)
        if (
            entry_observation.usable
            and entry_observation.calibrated
            and entry_observation.prices_available
            and entry_observation.candles
        ):
            candidate = entry_observation.candles[-1].close
            if candidate is not None and math.isfinite(candidate) and candidate > 0:
                entry_price = float(candidate)
        signal_id = (
            f"{self._session_id}:{self._last_analyzed_frame_id}:"
            f"{assessment.direction}:{captured_at.isoformat()}"
        )
        event = SignalEvent(
            signal_id=signal_id,
            session_id=self._session_id,
            asset=self.config.signals.asset,
            direction=assessment.direction,
            score=assessment.score,
            bull_score=assessment.bull_score,
            bear_score=assessment.bear_score,
            quality_score=assessment.quality_score,
            expiration_seconds=assessment.expiration,
            created_at=captured_at,
            expires_at=expires_at,
            frame_index=self._last_analyzed_frame_id,
            entry_observation_id=entry_observation_id,
            entry_price=entry_price,
            price_basis=(
                "estimated calibrated price"
                if entry_price is not None
                else "relative pixels"
            ),
            context_json=context,
            status="ACTIVE",
        )
        if self.signal_history.save(event):
            self._last_recorded_signal_id = signal_id
            self._last_recorded_entry_price = entry_price
            self._refresh_signal_history()
        elif self.signal_history.last_error:
            self._disable_signal_history(self.signal_history.last_error)

    def _resolve_signal_history(self) -> None:
        observation = self._latest_observation
        if (
            self._history_disabled
            or observation is None
            or not self._latest_observation_saved
            or not observation.usable
            or not observation.calibrated
            or not observation.prices_available
            or not observation.candles
        ):
            return
        captured_at = observation.captured_at
        close = observation.candles[-1].close
        if close is None:
            return
        context = context_fingerprint(
            asset=self.config.signals.asset,
            capture_region=observation.region,
            calibration=observation.calibration or {},
        )
        resolved = self.signal_history.resolve_due(
            captured_at=captured_at,
            asset=self.config.signals.asset,
            context_json=context,
            exit_price=float(close),
            observation_id=observation.observation_id,
            usable=observation.usable,
            calibrated=observation.calibrated,
        )
        if resolved:
            self._refresh_signal_history()
        elif self.signal_history.last_error:
            self._disable_signal_history(self.signal_history.last_error)

    def _refresh_overlay(self) -> None:
        cfg = self.config.analysis
        if (
            not cfg.enabled
            or not cfg.show_overlay
            or self._analysis is None
            or self._analysis.bounds is None
        ):
            self.preview.clear_overlay()
            return
        self.preview.set_overlay(self._analysis.bounds, self._analysis.series.candles)

    def _on_vision_enabled(self, enabled: bool) -> None:
        self.config.analysis.enabled = bool(enabled)
        if not enabled:
            self._analysis_worker.clear()
            self._analysis = None
            self._technical = None
            self._data_quality = None
            self._reset_chart()
            self.preview.clear_overlay()
            self.vision_panel.update_analysis(None)
            log.info("Vision analysis disabled")
        else:
            self.vision_panel.update_analysis(
                None,
                calibration_stale=self._calibration_stale(),
                calibrated=self.config.analysis.calibrated,
            )
            log.info("Vision analysis enabled")
        self._schedule_save()

    def _on_overlay_toggled(self, show: bool) -> None:
        self.config.analysis.show_overlay = bool(show)
        self._refresh_overlay()
        self._schedule_save()

    def _on_compare_toggled(self, compare: bool) -> None:
        self.config.analysis.compare_pixels = bool(compare)
        self.chart_view.set_compare(bool(compare))
        self._schedule_save()

    def _open_calibration(self) -> None:
        if self._analysis is None or self._analysis.bounds is None:
            QMessageBox.information(
                self,
                "Calibrate after scanning",
                "Start scanning with the chart visible so the plot area can be "
                "detected, then enter the two axis prices.",
            )
            return
        dialog = CalibrationDialog(self._analysis.bounds, self.config.analysis, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        cfg = self.config.analysis
        cfg.price_top = values["price_top"]
        cfg.price_bottom = values["price_bottom"]
        cfg.top_fraction = values["top_fraction"]
        cfg.bottom_fraction = values["bottom_fraction"]
        region = self.config.capture.region
        cfg.region = dict(region) if region is not None else None
        self._save_config()
        self._analysis = None
        self._reset_chart()
        self.preview.clear_overlay()
        self.vision_panel.update_analysis(None, calibrated=True)
        log.info(
            "Estimated price calibration: %.8g (top) / %.8g (bottom), anchors %.1f%% / %.1f%%",
            cfg.price_top,
            cfg.price_bottom,
            cfg.top_fraction * 100,
            cfg.bottom_fraction * 100,
        )
        self.statusBar().showMessage(
            "Estimated price mapping set. Prices are interpolated from visible axis labels.",
            7000,
        )

    def _clear_calibration(self) -> None:
        cfg = self.config.analysis
        cfg.price_top = None
        cfg.price_bottom = None
        cfg.top_fraction = 0.0
        cfg.bottom_fraction = 1.0
        cfg.region = None
        self._save_config()
        self._analysis = None
        self._reset_chart()
        self.preview.clear_overlay()
        self.vision_panel.update_analysis(None, calibrated=False)
        log.info("Price calibration cleared; candles remain in pixel units")

    def _on_stats(self, stats: CaptureStats) -> None:
        self._stats = stats
        self.capture_panel.update_stats(stats, self._processing_ms)
        if stats.state == "RUNNING" and self._worker is not None:
            self.capture_chip.set_status(
                f"Live \u00b7 {stats.measured_fps:.1f} FPS", COLORS["bull"]
            )

    def _on_capture_state(self, state: str) -> None:
        if state == "RUNNING":
            self.capture_panel.set_running(True, paused=False)
            self.capture_chip.set_status("Live", COLORS["bull"])
        elif state == "PAUSED":
            self.capture_panel.set_running(True, paused=True)
            self.capture_chip.set_status("Paused", COLORS["warn"])
            self.preview.set_live(False)
        elif state == "STOPPED":
            self.capture_panel.set_running(False)
            self.preview.set_live(False)
            self.preview.set_stale(False)
            self.capture_chip.set_status("Stopped", COLORS["faint"])
        elif state == "ERROR":
            self.capture_panel.set_running(False)
            self.capture_chip.set_status("Error", COLORS["danger"])
            self.preview.set_live(False)

    def _on_worker_finished(self) -> None:
        worker = self._worker
        if worker is not None and not worker.isRunning() and worker.state == "ERROR":
            log.debug("Capture worker finished after an error")

    def _on_capture_error(self, message: str) -> None:
        log.error("Capture error: %s", message)
        self.capture_panel.set_running(False)
        self.capture_chip.set_status("Error", COLORS["danger"])
        self.preview.set_live(False)
        self._stats = None
        if not self._closing and not self._capture_error_shown:
            self._capture_error_shown = True
            QMessageBox.critical(self, "Capture stopped", message)

    # ------------------------------------------------------------------
    # Settings and config persistence
    # ------------------------------------------------------------------
    def _on_asset_changed(self, asset: str) -> None:
        self.config.signals.asset = asset
        self.asset_label.setText(_elide(asset, 24))
        self.asset_label.setToolTip(asset)
        self._reset_signal()
        self._schedule_save()

    def _on_expiration_changed(self, mode: str, expirations: list[int]) -> None:
        self.config.signals.scanning_mode = mode
        self.config.signals.expirations = list(expirations) or list(EXPIRATIONS)
        self.signal_panel.set_focus(mode, expirations)
        self._reset_signal()
        self._schedule_save()
        log.info("Expiration focus: %s %s", mode, expirations)

    def _on_fps_changed(self, fps: int) -> None:
        self.config.capture.target_fps = int(fps)
        self._schedule_save()
        if self._is_capturing():
            log.info("Target FPS stored; restart capture to apply %d FPS", fps)

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            self.config.signals,
            self.config.capture,
            self.config.analysis,
            self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        self.config.signals.min_score = values["min_score"]
        self.config.signals.min_score_difference = values["min_score_difference"]
        self.config.signals.data_quality_threshold = values["data_quality_threshold"]
        self.config.signals.latency_threshold_ms = values["latency_threshold_ms"]
        self.config.capture.target_fps = values["target_fps"]
        self.config.analysis.interval_ms = values["interval_ms"]
        log.info(
            "Settings updated: min_score=%d diff=%d DQ=%d latency=%d ms fps=%d interval=%d ms",
            values["min_score"],
            values["min_score_difference"],
            values["data_quality_threshold"],
            values["latency_threshold_ms"],
            values["target_fps"],
            values["interval_ms"],
        )
        self._reset_signal()
        # Note: Analysis interval will apply on next frame submission
        self._save_config()

    def _open_about(self) -> None:
        dialog = AboutDialog(
            config_path=self.store.path,
            observation_path=self.observations.path,
            signal_history_path=self.signal_history.path,
            parent=self,
        )
        dialog.exec()

    def _schedule_save(self) -> None:
        if not self._closing:
            self._save_timer.start()

    def _save_config(self) -> None:
        self.config.ui.window_width = max(1180, self.width())
        self.config.ui.window_height = max(760, self.height())
        try:
            self.store.save(self.config)
        except OSError as exc:
            log.error("Could not save configuration: %s", exc)
            self.statusBar().showMessage(f"Could not save configuration: {exc}", 8000)

    # ------------------------------------------------------------------
    # Periodic UI updates
    # ------------------------------------------------------------------
    def _on_tick(self) -> None:
        self.clock_label.setText(datetime.now().strftime("%H:%M:%S"))

        state = self._worker.state if self._worker is not None else "IDLE"
        age = self._last_packet.age_seconds() if self._last_packet is not None else None
        fresh = age is not None and age <= 1.0

        if state == "RUNNING":
            if not fresh and self._last_packet is not None:
                self.preview.set_live(True)
                self.preview.set_stale(True, age or 0.0)
                self.capture_chip.set_status("Stale frame", COLORS["danger"])
            else:
                self.preview.set_live(self._last_packet is not None)
                self.preview.set_stale(False, age or 0.0)
                if self._stats is not None:
                    self.capture_chip.set_status(
                        f"Live \u00b7 {self._stats.measured_fps:.1f} FPS",
                        COLORS["bull"],
                    )

        stats = self._stats
        fps_ok = bool(
            stats is not None and stats.measured_fps >= 9.5 and stats.frames >= 3
        )
        latency_ok = self.signal_panel.latency_ok(
            stats, self._processing_ms, self.config.signals.latency_threshold_ms
        )
        capture_active: bool | None
        if self._worker is None:
            capture_active = None
        else:
            capture_active = state == "RUNNING"
        self.signal_panel.update_readiness(
            region_ok=self.config.capture.region is not None,
            capture_active=capture_active,
            fresh=fresh,
            fps_ok=fps_ok,
            latency_ok=latency_ok,
        )
        self._evaluate_signal()

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------
    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closing:
            super().closeEvent(event)
            return
        self._closing = True
        self._save_timer.stop()
        if hasattr(self, "_ticker"):
            self._ticker.stop()
        self._stop_capture(user=False)
        worker = getattr(self, "_analysis_worker", None)
        self._analysis_worker = None
        if worker is not None:
            worker.stop()
            try:
                worker.wait(1500)
                worker.deleteLater()
            except RuntimeError:
                pass
        self._record_lifecycle_transition("INVALIDATED")
        self._save_config()
        self.observations.close()
        self.signal_history.close()
        if self._log_handler is not None:
            logging.getLogger().removeHandler(self._log_handler)
            self._log_handler = None
        log.info("Application closed")
        super().closeEvent(event)
