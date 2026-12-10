"""Phase 8 expanded settings dialog with tabs for all tunable parameters."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import (
    ANALYSIS_INTERVAL_BOUNDS,
    CAPTURE_FPS_BOUNDS,
    AnalysisConfig,
    CaptureConfig,
    DATA_QUALITY_BOUNDS,
    LATENCY_THRESHOLD_BOUNDS,
    MIN_SCORE_BOUNDS,
    SCORE_DIFFERENCE_BOUNDS,
    SignalConfig,
)
from ui.theme import COLORS


class SettingsDialog(QDialog):
    def __init__(
        self,
        signals: SignalConfig,
        capture: CaptureConfig,
        analysis: AnalysisConfig,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setMinimumSize(560, 480)

        self._signals = signals
        self._capture = capture
        self._analysis = analysis

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.addTab(self._build_signal_tab(), "Signal gates")
        tabs.addTab(self._build_capture_tab(), "Capture")
        tabs.addTab(self._build_analysis_tab(), "Analysis")
        layout.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        button_container = QWidget()
        button_container.setStyleSheet(f"background-color: {COLORS['surface']};")
        button_layout = QHBoxLayout(button_container)
        button_layout.setContentsMargins(22, 12, 22, 12)
        button_layout.addWidget(buttons)
        layout.addWidget(button_container)

    def _build_signal_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)

        description = QLabel(
            "These gates are enforced by the signal engine. "
            "The confluence score is a technical checklist score, not a "
            "probability of winning."
        )
        description.setProperty("role", "muted")
        description.setWordWrap(True)
        layout.addWidget(description)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.score_slider = QSlider(Qt.Orientation.Horizontal)
        self.score_slider.setRange(*MIN_SCORE_BOUNDS)
        self.score_slider.setValue(self._signals.min_score)
        self.score_value = QLabel(f"{self._signals.min_score}/100")
        self.score_slider.valueChanged.connect(
            lambda v: self.score_value.setText(f"{v}/100")
        )
        score_row = QHBoxLayout()
        score_row.addWidget(self.score_slider, 1)
        score_row.addWidget(self.score_value)
        form.addRow("Minimum confluence score", score_row)

        self.diff_slider = QSlider(Qt.Orientation.Horizontal)
        self.diff_slider.setRange(*SCORE_DIFFERENCE_BOUNDS)
        self.diff_slider.setValue(self._signals.min_score_difference)
        self.diff_value = QLabel(f"{self._signals.min_score_difference}/100")
        self.diff_slider.valueChanged.connect(lambda v: self.diff_value.setText(f"{v}/100"))
        diff_row = QHBoxLayout()
        diff_row.addWidget(self.diff_slider, 1)
        diff_row.addWidget(self.diff_value)
        form.addRow("Score separation (bull vs bear)", diff_row)

        self.quality_slider = QSlider(Qt.Orientation.Horizontal)
        self.quality_slider.setRange(*DATA_QUALITY_BOUNDS)
        self.quality_slider.setValue(self._signals.data_quality_threshold)
        self.quality_value = QLabel(f"{self._signals.data_quality_threshold}/100")
        self.quality_slider.valueChanged.connect(
            lambda v: self.quality_value.setText(f"{v}/100")
        )
        quality_row = QHBoxLayout()
        quality_row.addWidget(self.quality_slider, 1)
        quality_row.addWidget(self.quality_value)
        form.addRow("Data quality threshold", quality_row)

        self.latency_spin = QSpinBox()
        self.latency_spin.setRange(*LATENCY_THRESHOLD_BOUNDS)
        self.latency_spin.setValue(self._signals.latency_threshold_ms)
        self.latency_spin.setSuffix(" ms")
        self.latency_spin.setMinimumWidth(100)
        form.addRow("Maximum latency", self.latency_spin)

        layout.addLayout(form)
        layout.addStretch(1)

        note = QLabel(
            "Lower thresholds make the scanner less selective; "
            "higher thresholds require stronger confluence."
        )
        note.setProperty("role", "tiny")
        note.setStyleSheet("color: #7E91A3;")
        note.setWordWrap(True)
        layout.addWidget(note)

        return widget

    def _build_capture_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)

        description = QLabel(
            "Screen capture settings. Higher FPS increases CPU usage but "
            "provides fresher frames for the signal engine."
        )
        description.setProperty("role", "muted")
        description.setWordWrap(True)
        layout.addWidget(description)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.fps_slider = QSlider(Qt.Orientation.Horizontal)
        self.fps_slider.setRange(*CAPTURE_FPS_BOUNDS)
        self.fps_slider.setValue(self._capture.target_fps)
        self.fps_value = QLabel(f"{self._capture.target_fps} FPS")
        self.fps_slider.valueChanged.connect(lambda v: self.fps_value.setText(f"{v} FPS"))
        fps_row = QHBoxLayout()
        fps_row.addWidget(self.fps_slider, 1)
        fps_row.addWidget(self.fps_value)
        form.addRow("Target frame rate", fps_row)

        layout.addLayout(form)
        layout.addStretch(1)

        note = QLabel(
            "15 FPS is recommended for most systems. Lower FPS reduces resource "
            "usage but may miss rapid chart changes."
        )
        note.setProperty("role", "tiny")
        note.setStyleSheet("color: #7E91A3;")
        note.setWordWrap(True)
        layout.addWidget(note)

        return widget

    def _build_analysis_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)

        description = QLabel(
            "Vision analysis runs in the background and processes captured frames. "
            "The interval controls how often new frames are analyzed."
        )
        description.setProperty("role", "muted")
        description.setWordWrap(True)
        layout.addWidget(description)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)

        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(*ANALYSIS_INTERVAL_BOUNDS)
        self.interval_spin.setValue(self._analysis.interval_ms)
        self.interval_spin.setSuffix(" ms")
        self.interval_spin.setSingleStep(50)
        self.interval_spin.setMinimumWidth(100)
        form.addRow("Analysis interval", self.interval_spin)

        layout.addLayout(form)
        layout.addStretch(1)

        note = QLabel(
            "500 ms (2 Hz) is recommended. Shorter intervals increase CPU usage. "
            "Longer intervals reduce responsiveness but save resources."
        )
        note.setProperty("role", "tiny")
        note.setStyleSheet("color: #7E91A3;")
        note.setWordWrap(True)
        layout.addWidget(note)

        return widget

    def values(self) -> dict:
        return {
            "min_score": self.score_slider.value(),
            "min_score_difference": self.diff_slider.value(),
            "data_quality_threshold": self.quality_slider.value(),
            "latency_threshold_ms": self.latency_spin.value(),
            "target_fps": self.fps_slider.value(),
            "interval_ms": self.interval_spin.value(),
        }
