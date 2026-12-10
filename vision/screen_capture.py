"""Screen capture engine for the Pocket Option chart shown in Brave.

Design constraints:
* ``mss`` reads the composited desktop. A window that is occluded or minimized
  cannot be read correctly; the app never pretends otherwise.
* Coordinates are physical pixels. DPI awareness is enabled before Qt starts.
* The capture thread measures real FPS, grab latency, jitter, missed schedule
  slots and frame age. Later phases consume these metrics.
* Wayland limitations are detected and reported, never swallowed.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

from utils.validation import coerce_region, format_region, region_within

try:
    import mss
    from mss.exception import ScreenShotError
except ImportError:  # pragma: no cover - dependency is declared
    mss = None

    class ScreenShotError(Exception):
        """Fallback when mss is unavailable."""

log = logging.getLogger(__name__)

MAX_CAPTURE_FPS = 30
MIN_CAPTURE_FPS = 1


class CaptureError(RuntimeError):
    """Raised when a frame cannot be captured; message is user-facing."""


# ---------------------------------------------------------------------------
# Environment probing
# ---------------------------------------------------------------------------
def detect_session_type() -> str:
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        session = os.environ.get("XDG_SESSION_TYPE", "").strip().lower()
        if session:
            return session
        if os.environ.get("WAYLAND_DISPLAY"):
            return "wayland"
        if os.environ.get("DISPLAY"):
            return "x11"
        return "headless"
    return platform.system().lower() or "unknown"


@dataclass(frozen=True)
class SessionInfo:
    os_name: str
    session_type: str
    backend: str
    capture_ok: bool
    monitors: list[dict[str, int]] = field(default_factory=list)
    detail: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def primary_monitor(self) -> dict[str, int] | None:
        return self.monitors[1] if len(self.monitors) > 1 else None

    @property
    def virtual_bounds(self) -> dict[str, int] | None:
        return self.monitors[0] if self.monitors else None

    @property
    def monitor_count(self) -> int:
        return max(0, len(self.monitors) - 1)

    def warning_text(self) -> str:
        return " ".join(self.warnings).strip()


def _capture_error_detail(exc: BaseException, session_type: str) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    if session_type == "wayland":
        return (
            "Screen capture failed under Wayland. In Phase 1 the capture engine "
            "uses mss, which relies on X11/XWayland and does not implement the "
            "PipeWire portal consent flow. Log in with an X11 session (or run "
            "the browser under XWayland) and try again. "
            f"Details: {message}"
        )
    if session_type == "headless":
        return (
            "No graphical display is available, so screen capture cannot work. "
            f"Start a desktop session and try again. Details: {message}"
        )
    return (
        "Screen capture failed. Check your display/screen-recording permission "
        f"and that a monitor is connected. Details: {message}"
    )


def probe_environment(test_capture: bool = True) -> SessionInfo:
    """Probe monitors and perform a tiny test grab. Never raises."""
    os_name = platform.system()
    session_type = detect_session_type()
    warnings: list[str] = []
    monitors: list[dict[str, int]] = []
    capture_ok = False
    detail = ""
    backend = "unavailable"

    if session_type == "wayland":
        warnings.append(
            "Wayland session detected. mss uses X11/XWayland APIs; capture may "
            "fail or only expose XWayland windows. X11 sessions are fully "
            "supported. Respect your compositor's screen-capture consent prompts."
        )
    if session_type == "headless":
        warnings.append("No DISPLAY detected: screen capture is unavailable.")

    if mss is None:
        return SessionInfo(
            os_name=os_name,
            session_type=session_type,
            backend="unavailable",
            capture_ok=False,
            monitors=[],
            detail="The 'mss' package is not installed. Run: pip install mss",
            warnings=warnings,
        )

    backend = {
        "windows": "mss / Windows desktop",
        "x11": "mss / X11",
        "wayland": "mss / X11-XWayland",
    }.get(session_type, f"mss / {session_type}")

    try:
        with mss.mss() as sct:
            monitors = [dict(m) for m in sct.monitors]
            if test_capture:
                if len(monitors) < 2:
                    raise CaptureError("No monitors reported by the capture backend.")
                primary = monitors[1]
                probe_w = min(32, int(primary["width"]))
                probe_h = min(32, int(primary["height"]))
                test_region = {
                    "left": int(primary["left"]),
                    "top": int(primary["top"]),
                    "width": max(8, probe_w),
                    "height": max(8, probe_h),
                }
                shot = sct.grab(test_region)
                capture_ok = shot.width > 0 and shot.height > 0
                if not capture_ok:
                    detail = "The test grab returned an empty image."
            else:
                capture_ok = len(monitors) > 1
    except Exception as exc:  # mss raises several backend-specific errors
        detail = _capture_error_detail(exc, session_type)
        log.warning("Capture probe failed: %s", detail)

    if sys.platform == "win32":
        detail = detail or (
            "Win32 capture via mss. Coordinates are physical pixels. Keep the "
            "Brave window visible and unoccluded while scanning."
        )
    elif session_type == "x11":
        detail = detail or (
            "X11 capture via mss. Keep the Brave window visible and unoccluded "
            "while scanning; compositor effects should not cover the chart."
        )
    elif session_type == "wayland" and capture_ok:
        detail = (
            "XWayland capture appears to work. Keep the Brave window visible; "
            "native Wayland windows or secure overlays may capture as black."
        )

    return SessionInfo(
        os_name=os_name,
        session_type=session_type,
        backend=backend,
        capture_ok=capture_ok,
        monitors=monitors,
        detail=detail,
        warnings=warnings,
    )


def list_monitors() -> list[dict[str, int]]:
    if mss is None:
        return []
    try:
        with mss.mss() as sct:
            return [dict(m) for m in sct.monitors]
    except Exception:
        log.exception("Could not enumerate monitors")
        return []


# ---------------------------------------------------------------------------
# Frame and metrics models
# ---------------------------------------------------------------------------
@dataclass(eq=False)
class FramePacket:
    """One visual observation. This is not a market tick."""

    frame: np.ndarray  # BGRA (mss native), read-only by convention
    index: int
    monotonic_ts: float
    wall_time: datetime
    capture_ms: float
    region: dict[str, int]

    @property
    def width(self) -> int:
        return int(self.frame.shape[1])

    @property
    def height(self) -> int:
        return int(self.frame.shape[0])

    def age_seconds(self, now: float | None = None) -> float:
        return max(0.0, (now if now is not None else time.perf_counter()) - self.monotonic_ts)


@dataclass(frozen=True)
class CaptureStats:
    frames: int
    measured_fps: float
    target_fps: int
    avg_capture_ms: float
    p95_capture_ms: float
    jitter_ms: float
    missed_schedule: int
    last_frame_age_s: float | None
    state: str


class FpsMeter:
    """Rolling FPS estimate based on real capture timestamps."""

    def __init__(self, window_seconds: float = 2.0, max_samples: int = 600) -> None:
        self.window_seconds = float(window_seconds)
        self._times: deque[float] = deque(maxlen=max_samples)

    def reset(self) -> None:
        self._times.clear()

    def tick(self, now: float | None = None) -> None:
        now = time.perf_counter() if now is None else float(now)
        self._times.append(now)
        self._trim(now)

    def _trim(self, now: float) -> None:
        horizon = now - self.window_seconds
        while self._times and self._times[0] < horizon:
            self._times.popleft()

    def fps(self, now: float | None = None) -> float:
        now = time.perf_counter() if now is None else float(now)
        self._trim(now)
        if len(self._times) < 2:
            return 0.0
        span = self._times[-1] - self._times[0]
        if span <= 1e-9:
            return 0.0
        return (len(self._times) - 1) / span

    def __len__(self) -> int:
        return len(self._times)


class RollingStats:
    """Bounded latency samples with average, p95 and jitter."""

    def __init__(self, maxlen: int = 180) -> None:
        self._values: deque[float] = deque(maxlen=maxlen)

    def add(self, value: float) -> None:
        self._values.append(float(value))

    def reset(self) -> None:
        self._values.clear()

    def average(self) -> float:
        return float(sum(self._values) / len(self._values)) if self._values else 0.0

    def percentile(self, q: float) -> float:
        if not self._values:
            return 0.0
        ordered = sorted(self._values)
        q = min(max(q, 0.0), 1.0)
        index = int(round(q * (len(ordered) - 1)))
        return float(ordered[index])

    def jitter(self) -> float:
        if len(self._values) < 2:
            return 0.0
        diffs = [
            abs(self._values[i] - self._values[i - 1])
            for i in range(1, len(self._values))
        ]
        return float(sum(diffs) / len(diffs))


# ---------------------------------------------------------------------------
# Capture worker
# ---------------------------------------------------------------------------
class CaptureWorker(QThread):
    """Background capture loop.

    Signals are emitted with ``FramePacket`` / ``CaptureStats`` objects. Grab
    latency is measured around ``mss.grab`` + the mandatory frame copy; UI
    processing latency is measured by the consumer.
    """

    frame_ready = Signal(object)
    stats_ready = Signal(object)
    error = Signal(str)
    state_changed = Signal(str)

    def __init__(self, region: dict[str, int], target_fps: int = 15, parent=None) -> None:
        super().__init__(parent)
        parsed = coerce_region(region)
        if parsed is None:
            raise ValueError(f"Invalid capture region: {region!r}")
        self.region = parsed
        self.target_fps = max(MIN_CAPTURE_FPS, min(MAX_CAPTURE_FPS, int(target_fps)))
        self._stop_event = threading.Event()
        self._paused = threading.Event()
        self._state = "IDLE"
        self._frames = 0
        self._missed = 0
        self._fps = FpsMeter()
        self._latency = RollingStats()
        self._last_frame_ts: float | None = None
        self._lock = threading.Lock()

    # -- control ----------------------------------------------------------
    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()

    def stop(self) -> None:
        self._stop_event.set()

    @property
    def state(self) -> str:
        return self._state

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.state_changed.emit(state)

    def _stats(self) -> CaptureStats:
        now = time.perf_counter()
        with self._lock:
            age = (
                max(0.0, now - self._last_frame_ts)
                if self._last_frame_ts is not None
                else None
            )
            return CaptureStats(
                frames=self._frames,
                measured_fps=self._fps.fps(now),
                target_fps=self.target_fps,
                avg_capture_ms=self._latency.average(),
                p95_capture_ms=self._latency.percentile(0.95),
                jitter_ms=self._latency.jitter(),
                missed_schedule=self._missed,
                last_frame_age_s=age,
                state=self._state,
            )

    # -- loop -------------------------------------------------------------
    def run(self) -> None:  # noqa: C901 - explicit scheduling loop
        if mss is None:
            self._set_state("ERROR")
            self.error.emit(
                "The 'mss' package is not installed. Run: pip install mss"
            )
            return

        interval = 1.0 / float(self.target_fps)
        expected: float | None = None
        last_stats = 0.0
        failed = False

        try:
            with mss.mss() as sct:
                virtual = dict(sct.monitors[0])
                if not region_within(self.region, virtual):
                    raise CaptureError(
                        "Capture region lies outside the virtual screen "
                        f"({format_region(self.region)} vs {virtual}). "
                        "Re-select the chart region."
                    )

                self._set_state("RUNNING")
                while not self._stop_event.is_set():
                    if self._paused.is_set():
                        if self._state != "PAUSED":
                            self._set_state("PAUSED")
                            self.stats_ready.emit(self._stats())
                        expected = None
                        self._stop_event.wait(0.05)
                        continue

                    if self._state == "PAUSED":
                        self._set_state("RUNNING")
                        expected = None

                    now = time.perf_counter()
                    if expected is None:
                        expected = now
                    if now < expected:
                        # Short waits keep stop/pause responsive.
                        self._stop_event.wait(min(expected - now, 0.02))
                        continue
                    if now > expected + interval:
                        behind = int((now - expected) / interval)
                        self._missed += max(1, behind)
                        expected = now

                    started = time.perf_counter()
                    try:
                        raw = sct.grab(region_to_monitor(self.region))
                    except ScreenShotError as exc:
                        raise CaptureError(
                            _capture_error_detail(exc, detect_session_type())
                        ) from exc
                    frame = np.array(raw, dtype=np.uint8, copy=True)
                    finished = time.perf_counter()

                    capture_ms = (finished - started) * 1000.0
                    self._fps.tick(finished)
                    self._latency.add(capture_ms)

                    with self._lock:
                        self._frames += 1
                        self._last_frame_ts = finished
                        index = self._frames

                    self.frame_ready.emit(
                        FramePacket(
                            frame=frame,
                            index=index,
                            monotonic_ts=finished,
                            wall_time=datetime.now(timezone.utc),
                            capture_ms=capture_ms,
                            region=dict(self.region),
                        )
                    )

                    expected += interval
                    if finished - last_stats >= 0.25:
                        last_stats = finished
                        self.stats_ready.emit(self._stats())

        except CaptureError as exc:
            failed = True
            self._set_state("ERROR")
            self.error.emit(str(exc))
        except Exception as exc:
            failed = True
            log.exception("Unexpected capture failure")
            self._set_state("ERROR")
            self.error.emit(f"Unexpected capture failure: {exc}")
        finally:
            self._latency.reset()
            if not failed:
                self._set_state("STOPPED")
            try:
                self.stats_ready.emit(self._stats())
            except RuntimeError:
                pass


# ---------------------------------------------------------------------------
# One-shot capture helpers
# ---------------------------------------------------------------------------
def screenshot_once(region: dict[str, int]) -> FramePacket:
    """Capture exactly one frame. Raises :class:`CaptureError` on failure."""
    parsed = coerce_region(region)
    if parsed is None:
        raise CaptureError(f"Invalid capture region: {region!r}")
    if mss is None:
        raise CaptureError("The 'mss' package is not installed. Run: pip install mss")

    started = time.perf_counter()
    try:
        with mss.mss() as sct:
            virtual = dict(sct.monitors[0])
            if not region_within(parsed, virtual):
                raise CaptureError(
                    "Capture region lies outside the virtual screen "
                    f"({format_region(parsed)} vs {virtual})."
                )
            raw = sct.grab(region_to_monitor(parsed))
            frame = np.array(raw, dtype=np.uint8, copy=True)
    except ScreenShotError as exc:
        raise CaptureError(_capture_error_detail(exc, detect_session_type())) from exc
    except CaptureError:
        raise
    except Exception as exc:
        raise CaptureError(f"Screen capture failed: {exc}") from exc

    finished = time.perf_counter()
    return FramePacket(
        frame=frame,
        index=1,
        monotonic_ts=finished,
        wall_time=datetime.now(timezone.utc),
        capture_ms=(finished - started) * 1000.0,
        region=parsed,
    )


def copy_region(region: dict[str, int]) -> dict[str, int]:
    return {key: int(region[key]) for key in ("x", "y", "w", "h")}


def region_to_monitor(region: dict[str, int]) -> dict[str, int]:
    """Translate the app's {x,y,w,h} region into mss's monitor dictionary."""
    return {
        "left": int(region["x"]),
        "top": int(region["y"]),
        "width": int(region["w"]),
        "height": int(region["h"]),
    }


def bgra_to_bgr(frame: np.ndarray) -> np.ndarray:
    """Convert mss BGRA to a contiguous BGR array (for OpenCV/plotting)."""
    if frame.ndim != 3 or frame.shape[2] != 4:
        raise ValueError(f"Expected BGRA frame with 4 channels, got {frame.shape}")
    return np.ascontiguousarray(frame[:, :, :3])


def save_frame_png(frame: np.ndarray, path: str | Path) -> Path:
    """Save a BGRA frame as PNG using an in-memory encode (Unicode safe)."""
    try:
        import cv2
    except ImportError as exc:  # pragma: no cover
        raise CaptureError("OpenCV is required to save snapshots.") from exc
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".png", bgra_to_bgr(frame))
    if not ok:
        raise CaptureError("Could not encode the snapshot as PNG.")
    destination.write_bytes(encoded.tobytes())
    return destination


def default_snapshot_path() -> Path:
    from utils.configuration import app_data_dir

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    return app_data_dir() / "snapshots" / f"chart_{stamp}.png"


def interval_ms(target_fps: int) -> float:
    fps = max(MIN_CAPTURE_FPS, min(MAX_CAPTURE_FPS, int(target_fps)))
    return 1000.0 / fps


def describe_region(region: dict[str, int] | None) -> str:
    return format_region(region)
