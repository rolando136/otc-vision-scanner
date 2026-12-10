"""Background vision worker.

Analysis is rate-limited and always consumes the newest submitted frame, so a
slow frame never builds a backlog. Frames are treated as read-only; the capture
engine allocates a fresh array per packet.
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QThread, Signal

from analysis.pipeline import CalibrationSpec, ChartAnalysis, analyze_frame

MIN_INTERVAL_MS = 250
MAX_INTERVAL_MS = 2000
DEFAULT_INTERVAL_MS = 500


class AnalysisWorker(QThread):
    # (ChartAnalysis, source frame, frame metadata)
    analysis_ready = Signal(object, object, object)
    analysis_failed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._frame = None
        self._spec: CalibrationSpec | None = None
        self._meta: dict | None = None
        self._pending = False
        self._interval = DEFAULT_INTERVAL_MS / 1000.0
        self._stop = threading.Event()
        self._wake = threading.Event()

    def submit(
        self,
        frame,
        spec: CalibrationSpec | None = None,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        meta: dict | None = None,
    ) -> None:
        interval_ms = max(MIN_INTERVAL_MS, min(MAX_INTERVAL_MS, int(interval_ms)))
        with self._lock:
            self._frame = frame
            self._spec = spec
            self._meta = meta
            self._pending = True
            self._interval = interval_ms / 1000.0
        self._wake.set()

    def clear(self) -> None:
        with self._lock:
            self._frame = None
            self._spec = None
            self._meta = None
            self._pending = False

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def run(self) -> None:
        next_due = 0.0
        while not self._stop.is_set():
            self._wake.wait(0.05)
            self._wake.clear()
            if self._stop.is_set():
                break
            now = time.perf_counter()
            if now < next_due:
                continue
            with self._lock:
                frame = self._frame
                spec = self._spec
                meta = self._meta
                interval = self._interval
                pending = self._pending
                self._pending = False
            if frame is None or not pending:
                continue
            try:
                analysis: ChartAnalysis = analyze_frame(frame, spec=spec)
            except Exception as exc:  # analysis must never kill capture
                try:
                    self.analysis_failed.emit(f"Vision analysis failed: {exc}")
                except RuntimeError:
                    break
                next_due = time.perf_counter() + interval
                continue
            try:
                self.analysis_ready.emit(analysis, frame, meta)
            except RuntimeError:
                break
            next_due = time.perf_counter() + interval
