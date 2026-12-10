"""Dashboard integration for on-demand snapshot scanning.

This module provides a bridge between the SnapshotScanner and the existing
Dashboard UI, handling:
- Scan button integration
- Progress updates
- Result display
- Signal engine integration
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, QThread, Signal

from analysis.signals import SignalEngine
from vision.snapshot_scanner import ScanResult, ScanState, SnapshotScanner

if TYPE_CHECKING:
    from analysis.pipeline import CalibrationSpec

log = logging.getLogger(__name__)


class ScanWorker(QThread):
    """Background thread worker for executing scans without blocking UI.
    
    Unlike the old CaptureWorker (continuous), this worker executes
    one scan per request and then finishes.
    """
    
    # Signals
    progress_updated = Signal(object)  # ScanState
    scan_completed = Signal(object)    # ScanResult
    scan_failed = Signal(str)          # error message
    
    def __init__(
        self,
        scanner: SnapshotScanner,
        region: dict[str, int],
        calibration_spec: CalibrationSpec | None,
        burst_size: int,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._scanner = scanner
        self._region = region
        self._calibration_spec = calibration_spec
        self._burst_size = burst_size
        
    def run(self) -> None:
        """Execute one scan and emit result."""
        try:
            result = self._scanner.scan(
                region=self._region,
                burst_size=self._burst_size,
                calibration_spec=self._calibration_spec,
                progress_callback=self._on_progress,
            )
            
            if result.success:
                self.scan_completed.emit(result)
            else:
                self.scan_failed.emit(result.error_message or "Scan failed")
                
        except Exception as exc:
            log.exception("Scan worker failed")
            self.scan_failed.emit(f"Unexpected error: {exc}")
    
    def _on_progress(self, state: ScanState) -> None:
        """Forward progress updates to UI."""
        self.progress_updated.emit(state)


class DashboardScanManager:
    """Manages on-demand scanning for the Dashboard.
    
    Responsibilities:
    - Initialize SnapshotScanner
    - Execute scans via background worker
    - Integrate SignalEngine for signal determination
    - Manage scan state and results
    """
    
    def __init__(self) -> None:
        self._scanner = SnapshotScanner()
        self._signal_engine = SignalEngine()
        self._current_worker: ScanWorker | None = None
        self._last_result: ScanResult | None = None
        self._scan_in_progress = False
        
    def initialize(self) -> tuple[bool, str]:
        """Initialize scanner and verify capture is working.
        
        Returns:
            (success, message) tuple
        """
        return self._scanner.initialize()
    
    def is_scanning(self) -> bool:
        """Check if a scan is currently in progress."""
        return self._scan_in_progress
    
    def get_last_result(self) -> ScanResult | None:
        """Get the last scan result."""
        return self._last_result
    
    def start_scan(
        self,
        region: dict[str, int],
        calibration_spec: CalibrationSpec | None = None,
        burst_size: int = 4,
        progress_callback: Any = None,
        completion_callback: Any = None,
        error_callback: Any = None,
    ) -> bool:
        """Start a new scan operation.
        
        Args:
            region: Screen region to capture
            calibration_spec: Optional price calibration
            burst_size: Number of frames to capture (3-5)
            progress_callback: Called with ScanState updates
            completion_callback: Called with ScanResult on success
            error_callback: Called with error message on failure
            
        Returns:
            True if scan started, False if already scanning
        """
        if self._scan_in_progress:
            log.warning("Scan already in progress, ignoring request")
            return False
        
        # Clean up previous worker
        if self._current_worker is not None:
            self._cleanup_worker()
        
        # Create new worker
        self._current_worker = ScanWorker(
            scanner=self._scanner,
            region=region,
            calibration_spec=calibration_spec,
            burst_size=burst_size,
        )
        
        # Connect signals
        if progress_callback is not None:
            self._current_worker.progress_updated.connect(progress_callback)
        
        if completion_callback is not None:
            self._current_worker.scan_completed.connect(
                lambda result: self._on_scan_completed(result, completion_callback)
            )
        
        if error_callback is not None:
            self._current_worker.scan_failed.connect(
                lambda error: self._on_scan_failed(error, error_callback)
            )
        
        # Start scan
        self._scan_in_progress = True
        self._current_worker.start()
        
        log.info("Scan started")
        return True
    
    def _on_scan_completed(
        self, result: ScanResult, callback: Any
    ) -> None:
        """Handle scan completion."""
        self._last_result = result
        self._scan_in_progress = False
        
        log.info(
            "Scan completed: signal=%s, confidence=%.1f, duration=%.0fms",
            result.signal,
            result.confidence,
            result.scan_duration_ms,
        )
        
        # Integrate signal engine for final signal determination
        if result.analysis is not None:
            # TODO: Integrate SignalEngine here for actual CALL/PUT/WAIT
            pass
        
        if callback is not None and callable(callback):
            callback(result)
        
        self._cleanup_worker()
    
    def _on_scan_failed(self, error: str, callback: Any) -> None:
        """Handle scan failure."""
        self._scan_in_progress = False
        
        log.error("Scan failed: %s", error)
        
        if callback is not None and callable(callback):
            callback(error)
        
        self._cleanup_worker()
    
    def _cleanup_worker(self) -> None:
        """Clean up the current worker thread."""
        if self._current_worker is not None:
            if self._current_worker.isRunning():
                self._current_worker.wait(2000)  # Wait up to 2 seconds
            self._current_worker.deleteLater()
            self._current_worker = None
    
    def cleanup(self) -> None:
        """Clean up resources on shutdown."""
        self._cleanup_worker()
        self._scan_in_progress = False
