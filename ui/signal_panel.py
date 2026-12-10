"""Signal card for the advisory Phase 6 confluence engine."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QWidget,
)

from analysis.signals import SignalAssessment
from config import EXPIRATIONS
from ui.theme import COLORS
from ui.widgets import Card, CheckRow, Separator
from vision.screen_capture import CaptureStats


class ScoreRow(QWidget):
    def __init__(self, label: str, style: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(4)

        caption = QLabel(label.upper())
        caption.setProperty("role", "tiny")
        layout.addWidget(caption, 0, 0)

        self.value = QLabel("\u2014")
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.value.setStyleSheet("color: #8194A6; font-size: 11px; font-weight: 700;")
        layout.addWidget(self.value, 0, 1)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setProperty(style, True)
        layout.addWidget(self.bar, 1, 0, 1, 2)
        layout.setColumnStretch(1, 1)

    def set_score(self, value: int | None, text: str | None = None) -> None:
        if value is None:
            self.bar.setValue(0)
            self.value.setText(text or "\u2014")
        else:
            self.bar.setValue(max(0, min(100, int(value))))
            self.value.setText(text or f"{value}/100")


class SignalPanel(Card):
    """Displays signal lifecycle, checklist scores and every hard WAIT gate."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Signal analysis", parent=parent)

        header = QHBoxLayout()
        self.direction = QLabel("WAIT")
        self.direction.setProperty("role", "direction")
        self.direction.setStyleSheet(f"color: {COLORS['warn']};")
        header.addWidget(self.direction)
        header.addStretch(1)

        status_box = QFrame()
        status_box.setProperty("role", "pill")
        status_layout = QHBoxLayout(status_box)
        status_layout.setContentsMargins(9, 4, 9, 4)
        status_layout.setSpacing(6)
        self.status_dot = QLabel()
        self.status_dot.setFixedSize(6, 6)
        self.status_dot.setStyleSheet(
            f"background-color: {COLORS['warn']}; border-radius: 3px;"
        )
        status_layout.addWidget(self.status_dot)
        self.status_text = QLabel("WAITING FOR ANALYSIS")
        self.status_text.setStyleSheet(
            f"color: {COLORS['warn']}; font-size: 9px; font-weight: 700;"
        )
        status_layout.addWidget(self.status_text)
        header.addWidget(status_box)
        self.body.addLayout(header)

        self.focus_label = QLabel()
        self.focus_label.setProperty("role", "mono")
        self.body.addWidget(self.focus_label)

        self.expiry_label = QLabel("No active signal")
        self.expiry_label.setProperty("role", "muted")
        self.body.addWidget(self.expiry_label)

        self.body.addWidget(Separator())

        self.bull_row = ScoreRow("Bullish confluence", "bull")
        self.bear_row = ScoreRow("Bearish confluence", "bear")
        self.quality_row = ScoreRow("Data quality", "quality")
        self.body.addWidget(self.bull_row)
        self.body.addWidget(self.bear_row)
        self.body.addWidget(self.quality_row)

        condition_row = QHBoxLayout()
        condition_caption = QLabel("MARKET CONDITION")
        condition_caption.setProperty("role", "tiny")
        condition_row.addWidget(condition_caption)
        condition_row.addStretch(1)
        self.condition_value = QLabel("\u2014")
        self.condition_value.setStyleSheet(
            "color: #8194A6; font-size: 11px; font-weight: 600;"
        )
        condition_row.addWidget(self.condition_value)
        self.body.addLayout(condition_row)

        self.explanation = QLabel(
            "Phase 6 combines visible-candle expiration profiles, horizons, EMA, "
            "MACD, RSI, swing structure and slope into a technical checklist. "
            "CALL/PUT appears only after all hard WAIT gates pass for three "
            "distinct analyzed frames. The score is not a win probability."
        )
        self.explanation.setProperty("role", "muted")
        self.explanation.setWordWrap(True)
        self.body.addWidget(self.explanation)

        self.body.addWidget(Separator())

        title = QLabel("HARD WAIT GATES")
        title.setProperty("role", "caption")
        self.body.addWidget(title)
        self.gate_rows: dict[str, CheckRow] = {}
        gate_specs = (
            ("technical", "Technical read available"),
            ("quality", "Data quality is usable"),
            ("quality_score", "Data quality threshold"),
            ("score", "Confluence score threshold"),
            ("separation", "Direction separation"),
            ("agreement", "Expiration profiles aligned"),
            ("expiration", "Winning expiration available"),
        )
        for key, label in gate_specs:
            row = CheckRow(label)
            self.gate_rows[key] = row
            self.body.addWidget(row)

        self.body.addWidget(Separator())
        title = QLabel("CAPTURE READINESS")
        title.setProperty("role", "caption")
        self.body.addWidget(title)
        self.region_check = CheckRow("Chart region configured")
        self.capture_check = CheckRow("Capture engine running")
        self.fresh_check = CheckRow("Frame is fresh (\u2264 1 s)")
        self.fps_check = CheckRow("Measured rate \u2265 9.5 FPS")
        self.latency_check = CheckRow("Latency within threshold")
        for row in (
            self.region_check,
            self.capture_check,
            self.fresh_check,
            self.fps_check,
            self.latency_check,
        ):
            self.body.addWidget(row)

        note = QLabel(
            "Read-only advisory only. No trade execution, trading-button clicks, "
            "account credentials or private APIs."
        )
        note.setProperty("role", "readonly")
        note.setWordWrap(True)
        self.body.addWidget(note)

        self.set_focus("MIXED", list(EXPIRATIONS))

    def set_focus(self, mode: str, expirations: list[int]) -> None:
        if mode.upper() == "MIXED":
            text = "MIXED \u00b7 5 / 10 / 15 / 30 / 60 seconds"
        else:
            seconds = expirations[0] if expirations else 10
            text = f"FOCUSED \u00b7 {seconds} seconds"
        self.focus_label.setText(text)

    def update_signal(self, assessment: SignalAssessment | None) -> None:
        """Render one engine assessment; WAIT remains during confirmation."""
        if assessment is None:
            self.direction.setText("WAIT")
            self.status_text.setText("WAITING FOR ANALYSIS")
            self._set_status_color(COLORS["warn"])
            self.bull_row.set_score(None)
            self.bear_row.set_score(None)
            self.quality_row.set_score(None)
            self.condition_value.setText("\u2014")
            self.expiry_label.setText("No active signal")
            for row in self.gate_rows.values():
                row.set_state(None)
            return

        self.direction.setText(assessment.direction)
        self.status_text.setText(assessment.status)
        if assessment.state == "CONFIRMED":
            color = COLORS["bull"] if assessment.direction == "CALL" else COLORS["bear"]
        elif assessment.state == "CONFIRMING":
            color = COLORS["info"]
        elif assessment.state in ("EXPIRED", "INVALIDATED"):
            color = COLORS["faint"]
        elif assessment.state == "BLOCKED":
            color = COLORS["danger"]
        else:
            color = COLORS["warn"]
        self._set_status_color(color)

        self.bull_row.set_score(round(assessment.bull_score), f"{assessment.bull_score:.1f}/100")
        self.bear_row.set_score(round(assessment.bear_score), f"{assessment.bear_score:.1f}/100")
        if assessment.quality_score is None:
            self.quality_row.set_score(None, "unavailable")
        else:
            self.quality_row.set_score(
                round(assessment.quality_score),
                f"{assessment.quality_score:.0f}/100 \u00b7 {assessment.quality_level}",
            )

        self.condition_value.setText(
            f"{assessment.agreement} \u00b7 {assessment.separation:.0f} separation"
        )
        if assessment.state == "CONFIRMED" and assessment.expires_in is not None:
            self.expiry_label.setText(
                f"{assessment.expiration}s advisory \u00b7 expires in "
                f"{assessment.expires_in:.1f}s"
            )
        elif assessment.state == "CONFIRMING":
            self.expiry_label.setText(
                f"Candidate {assessment.candidate_direction} \u00b7 "
                f"{assessment.candidate_count}/{assessment.confirm_required} distinct frames"
            )
        else:
            self.expiry_label.setText("No active signal")

        incoming = assessment.gate_map
        for key, gate in incoming.items():
            row = self.gate_rows.get(key)
            if row is None:
                continue
            row.label.setText(gate.label)
            row.set_state(gate.passed)
            row.setToolTip(gate.detail or gate.label)

    def _set_status_color(self, color: str) -> None:
        self.status_dot.setStyleSheet(f"background-color: {color}; border-radius: 3px;")
        self.status_text.setStyleSheet(
            f"color: {color}; font-size: 9px; font-weight: 700;"
        )
        self.direction.setStyleSheet(f"color: {color};")

    def update_readiness(
        self,
        *,
        region_ok: bool,
        capture_active: bool | None,
        fresh: bool,
        fps_ok: bool,
        latency_ok: bool,
    ) -> None:
        self.region_check.set_state(region_ok)
        self.capture_check.set_state(capture_active)
        active = capture_active is True
        self.fresh_check.set_state(fresh if active else None)
        self.fps_check.set_state(fps_ok if active else None)
        self.latency_check.set_state(latency_ok if active else None)

    def latency_ok(
        self, stats: CaptureStats | None, processing_ms: float, threshold_ms: int
    ) -> bool:
        if stats is None:
            return False
        return (stats.avg_capture_ms + processing_ms) <= float(threshold_ms)
