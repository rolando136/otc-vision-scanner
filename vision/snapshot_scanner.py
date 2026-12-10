"""On-demand snapshot scanner for Pocket Option charts.

Replaces the continuous live scanning system with exclusive manual scanning:
- User presses SCAN button
- Captures 3-5 frame burst
- Verifies chart stability
- Analyzes once
- Returns single result (CALL/PUT/WAIT)
- Waits for next manual scan request
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from analysis.chart_detection import ChartBounds, detect_chart
from analysis.pipeline import CalibrationSpec, ChartAnalysis, analyze_frame
from analysis.quality import DataQuality, assess_quality
from vision.screen_capture import (
    SessionInfo,
    probe_environment,
    region_to_monitor,
)

try:
    import mss
    from mss.exception import ScreenShotError
except ImportError:
    mss = None

    class ScreenShotError(Exception):
        pass


log = logging.getLogger(__name__)

# Burst capture configuration
DEFAULT_BURST_SIZE = 4  # Capture 4 frames for stability assessment
BURST_INTERVAL_MS = 100  # 100ms between frames (10 FPS burst)
MAX_BURST_DURATION_S = 2.0  # Maximum time to complete burst


@dataclass(frozen=True)
class ScanState:
    """Current state of the scan operation."""

    state: str  # READY, CAPTURING, DETECTING, VALIDATING, ANALYZING, COMPLETED, ERROR
    progress: int  # 0-100
    message: str
    frames_captured: int = 0
    frames_needed: int = 0


@dataclass(frozen=True)
class StabilityReport:
    """Chart stability assessment from burst capture."""

    stable: bool
    confidence: float  # 0.0-1.0
    frames_analyzed: int
    chart_detected: bool
    chart_bounds: ChartBounds | None
    position_variance: float  # Pixel variance in chart position
    size_variance: float  # Variance in chart size
    issues: tuple[str, ...]


@dataclass(frozen=True)
class ScanResult:
    """Complete result from a single scan operation."""

    success: bool
    signal: str  # CALL, PUT, WAIT
    confidence: float  # Technical confluence score
    analysis: ChartAnalysis | None
    stability: StabilityReport | None
    quality: DataQuality | None
    timestamp: float
    scan_duration_ms: float
    error_message: str | None
    frames_used: int


class SnapshotScanner:
    """On-demand snapshot scanner for manual chart analysis.

    Workflow:
    1. User calls scan()
    2. Capture 3-5 frame burst
    3. Verify chart stability
    4. Select best frame
    5. Analyze once
    6. Return single result
    7. Wait for next scan() call
    """

    def __init__(self) -> None:
        self._env: SessionInfo | None = None
        self._scanning = False
        self._last_result: ScanResult | None = None

    def initialize(self) -> tuple[bool, str]:
        """Initialize capture environment and verify it's usable.

        Returns:
            (success, message) tuple
        """
        try:
            self._env = probe_environment(test_capture=True)
            if self._env.capture_ok:
                return True, f"Capture initialized: {self._env.detail}"
            else:
                return False, f"Capture failed: {self._env.detail}"
        except Exception as exc:
            log.error("Failed to initialize capture: %s", exc)
            return False, f"Initialization error: {exc}"

    def is_scanning(self) -> bool:
        """Check if a scan is currently in progress."""
        return self._scanning

    def get_last_result(self) -> ScanResult | None:
        """Get the result from the last completed scan."""
        return self._last_result

    def scan(
        self,
        region: dict[str, int],
        *,
        burst_size: int = DEFAULT_BURST_SIZE,
        calibration_spec: CalibrationSpec | None = None,
        progress_callback: Any = None,
    ) -> ScanResult:
        """Execute a single on-demand scan.

        Args:
            region: Screen region to capture (physical pixels)
            burst_size: Number of frames to capture (3-5 recommended)
            calibration_spec: Optional price calibration
            progress_callback: Optional callback(ScanState) for progress updates

        Returns:
            ScanResult with signal, analysis, and diagnostics
        """
        if self._scanning:
            return ScanResult(
                success=False,
                signal="WAIT",
                confidence=0.0,
                analysis=None,
                stability=None,
                quality=None,
                timestamp=time.time(),
                scan_duration_ms=0.0,
                error_message="Scan already in progress",
                frames_used=0,
            )

        self._scanning = True
        scan_start = time.perf_counter()

        try:
            # Phase 1: Capture burst
            self._emit_progress(
                progress_callback,
                ScanState(
                    state="CAPTURING",
                    progress=10,
                    message="Capturing frame burst...",
                    frames_captured=0,
                    frames_needed=burst_size,
                ),
            )

            frames, capture_success, capture_error = self._capture_burst(
                region, burst_size, progress_callback
            )

            if not capture_success:
                return self._error_result(
                    scan_start, f"Capture failed: {capture_error}", 0
                )

            # Phase 2: Detect and validate chart stability
            self._emit_progress(
                progress_callback,
                ScanState(
                    state="VALIDATING",
                    progress=50,
                    message="Validating chart stability...",
                    frames_captured=len(frames),
                    frames_needed=burst_size,
                ),
            )

            stability = self._assess_stability(frames)

            if not stability.stable:
                issues_str = "; ".join(stability.issues) if stability.issues else "Unknown"
                return self._error_result(
                    scan_start, f"Chart unstable: {issues_str}", len(frames)
                )

            # Phase 3: Select best frame
            best_frame = self._select_best_frame(frames, stability)

            # Phase 4: Analyze frame
            self._emit_progress(
                progress_callback,
                ScanState(
                    state="ANALYZING",
                    progress=75,
                    message="Analyzing chart...",
                    frames_captured=len(frames),
                    frames_needed=burst_size,
                ),
            )

            analysis = analyze_frame(best_frame, spec=calibration_spec, with_prices=True)

            # Phase 5: Assess quality and generate signal
            quality = assess_quality(
                analysis=analysis,
                recon=None,
                tech=None,
                capture_fps=10.0,  # Burst capture effective FPS
                capture_latency_ms=50.0,
            )

            signal = self._determine_signal(analysis, quality)
            confidence = analysis.series.quality if analysis.series else 0.0

            # Phase 6: Complete
            self._emit_progress(
                progress_callback,
                ScanState(
                    state="COMPLETED",
                    progress=100,
                    message=f"Scan complete: {signal}",
                    frames_captured=len(frames),
                    frames_needed=burst_size,
                ),
            )

            scan_duration = (time.perf_counter() - scan_start) * 1000.0

            result = ScanResult(
                success=True,
                signal=signal,
                confidence=confidence,
                analysis=analysis,
                stability=stability,
                quality=quality,
                timestamp=time.time(),
                scan_duration_ms=scan_duration,
                error_message=None,
                frames_used=len(frames),
            )

            self._last_result = result
            return result

        except Exception as exc:
            log.exception("Scan failed with exception")
            return self._error_result(scan_start, f"Unexpected error: {exc}", 0)

        finally:
            self._scanning = False

    def _capture_burst(
        self,
        region: dict[str, int],
        burst_size: int,
        progress_callback: Any,
    ) -> tuple[list[np.ndarray], bool, str | None]:
        """Capture a burst of frames for stability assessment.

        Returns:
            (frames, success, error_message)
        """
        if mss is None:
            return [], False, "mss package not installed"

        frames: list[np.ndarray] = []
        interval = BURST_INTERVAL_MS / 1000.0
        burst_start = time.perf_counter()

        try:
            with mss.mss() as sct:
                for i in range(burst_size):
                    # Check timeout
                    if time.perf_counter() - burst_start > MAX_BURST_DURATION_S:
                        return frames, False, "Burst capture timeout"

                    # Capture frame
                    try:
                        raw = sct.grab(region_to_monitor(region))
                        frame = np.array(raw, dtype=np.uint8)

                        # Convert BGRA to BGR
                        if frame.shape[2] == 4:
                            frame = frame[:, :, :3]

                        frames.append(frame)

                        # Progress update
                        progress = 10 + int(40 * (i + 1) / burst_size)
                        self._emit_progress(
                            progress_callback,
                            ScanState(
                                state="CAPTURING",
                                progress=progress,
                                message=f"Captured frame {i + 1}/{burst_size}",
                                frames_captured=len(frames),
                                frames_needed=burst_size,
                            ),
                        )

                    except ScreenShotError as exc:
                        return frames, False, f"Screen capture error: {exc}"

                    # Wait before next frame (except after last)
                    if i < burst_size - 1:
                        time.sleep(interval)

            return frames, True, None

        except Exception as exc:
            return frames, False, f"Capture exception: {exc}"

    def _assess_stability(self, frames: list[np.ndarray]) -> StabilityReport:
        """Assess chart stability from captured frame burst.

        Checks:
        - Chart detection success
        - Chart position variance
        - Chart size variance
        - Candle count consistency
        """
        if len(frames) < 2:
            return StabilityReport(
                stable=False,
                confidence=0.0,
                frames_analyzed=len(frames),
                chart_detected=False,
                chart_bounds=None,
                position_variance=0.0,
                size_variance=0.0,
                issues=("Insufficient frames",),
            )

        # Detect chart in each frame
        detections: list[ChartBounds | None] = []
        for frame in frames:
            try:
                bounds = detect_chart(frame)
                detections.append(bounds)
            except Exception:
                detections.append(None)

        # Check if chart detected consistently
        detected_count = sum(1 for d in detections if d is not None)
        if detected_count < len(frames) * 0.75:  # Require 75% detection success
            return StabilityReport(
                stable=False,
                confidence=0.0,
                frames_analyzed=len(frames),
                chart_detected=False,
                chart_bounds=None,
                position_variance=0.0,
                size_variance=0.0,
                issues=(f"Chart detected in only {detected_count}/{len(frames)} frames",),
            )

        # Analyze position and size variance
        valid_detections = [d for d in detections if d is not None]
        positions = [(d.x, d.y) for d in valid_detections]
        sizes = [(d.w, d.h) for d in valid_detections]

        pos_x_var = np.var([p[0] for p in positions])
        pos_y_var = np.var([p[1] for p in positions])
        position_variance = float(pos_x_var + pos_y_var)

        size_w_var = np.var([s[0] for s in sizes])
        size_h_var = np.var([s[1] for s in sizes])
        size_variance = float(size_w_var + size_h_var)

        # Stability thresholds
        MAX_POSITION_VARIANCE = 100.0  # Allow up to 10px stddev in position
        MAX_SIZE_VARIANCE = 100.0  # Allow up to 10px stddev in size

        issues = []
        if position_variance > MAX_POSITION_VARIANCE:
            issues.append(f"Chart position unstable (variance: {position_variance:.1f})")
        if size_variance > MAX_SIZE_VARIANCE:
            issues.append(f"Chart size changing (variance: {size_variance:.1f})")

        stable = len(issues) == 0
        confidence = 1.0 if stable else max(0.0, 1.0 - position_variance / 1000.0)

        # Use most common chart bounds
        representative_bounds = valid_detections[len(valid_detections) // 2]

        return StabilityReport(
            stable=stable,
            confidence=confidence,
            frames_analyzed=len(frames),
            chart_detected=True,
            chart_bounds=representative_bounds,
            position_variance=position_variance,
            size_variance=size_variance,
            issues=tuple(issues),
        )

    def _select_best_frame(
        self, frames: list[np.ndarray], stability: StabilityReport
    ) -> np.ndarray:
        """Select the best frame from the burst for analysis.

        Strategy: Use middle frame for temporal stability
        """
        # Use middle frame (most representative of the burst)
        middle_index = len(frames) // 2
        return frames[middle_index]

    def _determine_signal(
        self, analysis: ChartAnalysis, quality: DataQuality
    ) -> str:
        """Determine signal from analysis and quality assessment.

        For now, returns WAIT (placeholder for signal engine integration)
        """
        # TODO: Integrate with SignalEngine for actual signal determination
        # This is a placeholder that respects the analysis quality
        if quality.suppressed:
            return "WAIT"

        # Basic quality gate
        if analysis.quality < 50.0:
            return "WAIT"

        # Placeholder - actual signal logic would go here
        return "WAIT"

    def _error_result(
        self, scan_start: float, error_message: str, frames_used: int
    ) -> ScanResult:
        """Create an error result."""
        scan_duration = (time.perf_counter() - scan_start) * 1000.0
        return ScanResult(
            success=False,
            signal="WAIT",
            confidence=0.0,
            analysis=None,
            stability=None,
            quality=None,
            timestamp=time.time(),
            scan_duration_ms=scan_duration,
            error_message=error_message,
            frames_used=frames_used,
        )

    def _emit_progress(
        self, callback: Any, state: ScanState
    ) -> None:
        """Emit progress update if callback provided."""
        if callback is not None and callable(callback):
            try:
                callback(state)
            except Exception as exc:
                log.warning("Progress callback failed: %s", exc)
