"""Compact floating signal widget - always-on-top minimal signal display.

This widget appears as a separate window that stays on top of all other windows,
showing the current signal status, confluence score, and key metrics. The main
dashboard can be minimized while this compact widget remains visible.

Designed for traders who want minimal screen space usage while monitoring signals.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from ui.theme import COLORS

if TYPE_CHECKING:
    from analysis.signals import SignalAssessment


class CompactSignalWidget(QWidget):
    """Minimal floating signal display that stays on top of all windows."""

    openDashboardRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        
        # Make it a separate window that stays on top
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        
        self.setFixedSize(240, 180)
        self.setWindowTitle("OTC Signal")
        
        # State
        self._signal_direction = "WAIT"
        self._confluence_score = 0
        self._data_quality = 0.0
        self._capture_fps = 0.0
        self._detection_status = "missing"
        self._expiration = ""
        self._asset = "EURUSD OTC"
        
        # Dragging
        self._dragging = False
        self._drag_position = None
        
        self._build_ui()
        self._update_display()
    
    def _build_ui(self) -> None:
        """Build the compact UI."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        
        # Asset label
        self.asset_label = QLabel(self._asset)
        self.asset_label.setStyleSheet(
            "font-size: 10px; font-weight: 600; color: #8FA3B6; "
            "padding: 2px 0px;"
        )
        self.asset_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.asset_label)
        
        # Signal direction (large)
        self.signal_label = QLabel(self._signal_direction)
        self.signal_label.setStyleSheet(
            "font-size: 32px; font-weight: 700; color: #F0F7FD; "
            "padding: 8px 0px;"
        )
        self.signal_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.signal_label)
        
        # Confluence score
        self.score_label = QLabel(f"Confluence: {self._confluence_score}/100")
        self.score_label.setStyleSheet(
            "font-size: 11px; font-weight: 500; color: #B8D0E3; "
            "padding: 2px 0px;"
        )
        self.score_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.score_label)
        
        # Expiration
        self.expiration_label = QLabel(self._expiration if self._expiration else "No expiration")
        self.expiration_label.setStyleSheet(
            "font-size: 10px; font-weight: 500; color: #7E91A3; "
            "padding: 2px 0px;"
        )
        self.expiration_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.expiration_label)
        
        # Status indicators (compact)
        self.status_label = QLabel("● Chart: OK | DQ: 0%")
        self.status_label.setStyleSheet(
            "font-size: 9px; color: #6B8299; padding: 4px 0px;"
        )
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status_label)
        
        layout.addStretch(1)
        
        # Dashboard button
        self.dashboard_btn = QPushButton("Open Dashboard")
        self.dashboard_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {COLORS['surface']};
                color: #B8D0E3;
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 9px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: #1A2836;
                border-color: {COLORS['accent_dim']};
            }}
            """
        )
        self.dashboard_btn.clicked.connect(self.openDashboardRequested.emit)
        layout.addWidget(self.dashboard_btn)
        
        # Set background
        self.setStyleSheet(
            f"""
            CompactSignalWidget {{
                background-color: {COLORS['bg']};
                border: 2px solid {COLORS['border']};
                border-radius: 8px;
            }}
            """
        )
    
    def _update_display(self) -> None:
        """Update all labels based on current state."""
        # Signal direction with color
        if self._signal_direction == "CALL":
            color = COLORS["bull"]
        elif self._signal_direction == "PUT":
            color = COLORS["danger"]
        else:
            color = "#8FA3B6"
        
        self.signal_label.setText(self._signal_direction)
        self.signal_label.setStyleSheet(
            f"font-size: 32px; font-weight: 700; color: {color}; "
            f"padding: 8px 0px;"
        )
        
        # Confluence score with color
        if self._confluence_score >= 85:
            score_color = COLORS["bull"]
        elif self._confluence_score >= 70:
            score_color = "#FFD740"
        else:
            score_color = "#7E91A3"
        
        self.score_label.setText(f"Confluence: {self._confluence_score}/100")
        self.score_label.setStyleSheet(
            f"font-size: 11px; font-weight: 500; color: {score_color}; "
            f"padding: 2px 0px;"
        )
        
        # Expiration
        exp_text = self._expiration if self._expiration else "No expiration"
        self.expiration_label.setText(exp_text)
        
        # Status indicators
        if self._detection_status == "success":
            chart_status = "✓ Chart"
            chart_color = COLORS["bull"]
        elif self._detection_status == "partial":
            chart_status = "⚠ Chart"
            chart_color = "#FFD740"
        else:
            chart_status = "✗ Chart"
            chart_color = COLORS["danger"]
        
        # Data quality color
        if self._data_quality >= 90:
            dq_color = COLORS["bull"]
        elif self._data_quality >= 70:
            dq_color = "#FFD740"
        else:
            dq_color = COLORS["danger"]
        
        status_text = f"<span style='color: {chart_color};'>●</span> {chart_status} | <span style='color: {dq_color};'>DQ: {self._data_quality:.0f}%</span>"
        
        if self._capture_fps > 0:
            fps_color = COLORS["bull"] if self._capture_fps >= 10 else "#FFD740"
            status_text += f" | <span style='color: {fps_color};'>{self._capture_fps:.1f} FPS</span>"
        
        self.status_label.setText(status_text)
    
    # -- Public API -------------------------------------------------------
    
    def set_signal(
        self,
        assessment: SignalAssessment | None,
        asset: str = "EURUSD OTC",
    ) -> None:
        """Update signal display."""
        if assessment is None or assessment.state != "CONFIRMED":
            self._signal_direction = "WAIT"
            self._confluence_score = 0
            self._expiration = ""
        else:
            self._signal_direction = assessment.direction
            self._confluence_score = assessment.confluence
            if assessment.expiration_minutes is not None:
                self._expiration = f"{assessment.expiration_minutes}min"
            else:
                self._expiration = ""
        
        self._asset = asset
        self.asset_label.setText(asset)
        self._update_display()
    
    def set_metrics(
        self,
        data_quality: float = 0.0,
        capture_fps: float = 0.0,
        detection_status: str = "missing",
    ) -> None:
        """Update status metrics."""
        self._data_quality = data_quality
        self._capture_fps = capture_fps
        self._detection_status = detection_status
        self._update_display()
    
    def clear(self) -> None:
        """Clear all signal data."""
        self._signal_direction = "WAIT"
        self._confluence_score = 0
        self._data_quality = 0.0
        self._capture_fps = 0.0
        self._detection_status = "missing"
        self._expiration = ""
        self._update_display()
    
    # -- Window dragging --------------------------------------------------
    
    def mousePressEvent(self, event) -> None:  # noqa: N802
        """Begin dragging."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_position = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
    
    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        """Update position while dragging."""
        if self._dragging and self._drag_position is not None:
            self.move(event.globalPosition().toPoint() - self._drag_position)
            event.accept()
    
    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        """End dragging."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            event.accept()
    
    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        """Double-click to open dashboard."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.openDashboardRequested.emit()
            event.accept()
    
    # -- Custom painting --------------------------------------------------
    
    def paintEvent(self, event) -> None:  # noqa: N802
        """Custom paint for rounded corners and border."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Background
        painter.setBrush(QColor(COLORS["bg"]))
        painter.setPen(QPen(QColor(COLORS["border"]), 2))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 8, 8)
        
        painter.end()
        
        # Let child widgets paint normally
        super().paintEvent(event)
