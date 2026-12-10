"""Scan button widget for on-demand snapshot scanning.

Replaces the Start/Stop capture controls with a single SCAN button
and progress indicator.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from vision.snapshot_scanner import ScanState


class ScanButtonWidget(QWidget):
    """Widget with SCAN button and progress indicator.
    
    States:
    - READY: Green SCAN button enabled
    - SCANNING: Button disabled, progress bar shown
    - COMPLETED: Shows result briefly, then returns to READY
    - ERROR: Shows error, then returns to READY
    """
    
    scan_requested = Signal()  # Emitted when user clicks SCAN
    
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_ui()
        self._set_state_ready()
    
    def _setup_ui(self) -> None:
        """Create UI elements."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Scan button (large, prominent)
        self._scan_button = QPushButton("SCAN CHART")
        self._scan_button.setMinimumHeight(50)
        self._scan_button.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                font-size: 16px;
                font-weight: bold;
                border-radius: 4px;
                border: none;
            }
            QPushButton:hover {
                background-color: #218838;
            }
            QPushButton:pressed {
                background-color: #1e7e34;
            }
            QPushButton:disabled {
                background-color: #6c757d;
            }
        """)
        self._scan_button.clicked.connect(self._on_scan_clicked)
        layout.addWidget(self._scan_button)
        
        # Progress frame (hidden initially)
        self._progress_frame = QFrame()
        self._progress_frame.setFrameStyle(QFrame.Shape.StyledPanel)
        progress_layout = QVBoxLayout(self._progress_frame)
        
        # Status label
        self._status_label = QLabel("Ready")
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        progress_layout.addWidget(self._status_label)
        
        # Progress bar
        self._progress_bar = QProgressBar()
        self._progress_bar.setMinimum(0)
        self._progress_bar.setMaximum(100)
        self._progress_bar.setValue(0)
        progress_layout.addWidget(self._progress_bar)
        
        # Detail label (frames captured, etc.)
        self._detail_label = QLabel("")
        self._detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._detail_label.setStyleSheet("color: #6c757d; font-size: 11px;")
        progress_layout.addWidget(self._detail_label)
        
        self._progress_frame.hide()
        layout.addWidget(self._progress_frame)
    
    def _on_scan_clicked(self) -> None:
        """Handle SCAN button click."""
        self.scan_requested.emit()
    
    def set_state_ready(self) -> None:
        """Set UI to READY state."""
        self._scan_button.setEnabled(True)
        self._scan_button.setText("SCAN CHART")
        self._progress_frame.hide()
    
    def set_state_scanning(self) -> None:
        """Set UI to SCANNING state."""
        self._scan_button.setEnabled(False)
        self._scan_button.setText("SCANNING...")
        self._progress_frame.show()
        self._status_label.setText("Preparing scan...")
        self._progress_bar.setValue(0)
        self._detail_label.setText("")
    
    def update_progress(self, state: ScanState) -> None:
        """Update progress from scan state."""
        self._progress_bar.setValue(state.progress)
        self._status_label.setText(state.message)
        
        # Show frame counter if available
        if state.frames_needed > 0:
            self._detail_label.setText(
                f"Frame {state.frames_captured}/{state.frames_needed}"
            )
        else:
            self._detail_label.setText("")
    
    def set_state_completed(self, signal: str, confidence: float) -> None:
        """Set UI to COMPLETED state."""
        self._scan_button.setEnabled(True)
        self._scan_button.setText("SCAN AGAIN")
        self._progress_frame.hide()
    
    def set_state_error(self, error: str) -> None:
        """Set UI to ERROR state."""
        self._scan_button.setEnabled(True)
        self._scan_button.setText("SCAN AGAIN")
        self._status_label.setText(f"Error: {error}")
        self._status_label.setStyleSheet("color: #dc3545;")
        self._progress_bar.setValue(0)
    
    def _set_state_ready(self) -> None:
        """Internal helper for initial ready state."""
        self.set_state_ready()
