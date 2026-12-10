"""Phase 1 capture-engine tests: metrics, validation, real frames, lifecycle."""

from __future__ import annotations

import time

import numpy as np
import pytest

from vision.screen_capture import (
    CaptureError,
    CaptureWorker,
    FpsMeter,
    RollingStats,
    bgra_to_bgr,
    probe_environment,
    screenshot_once,
)
from utils.validation import coerce_region, region_within


def test_fps_meter_uses_real_timestamps() -> None:
    meter = FpsMeter(window_seconds=2.0)
    for index in range(21):
        meter.tick(index * 0.05)
    assert meter.fps(1.0) == pytest.approx(20.0, rel=0.02)
    assert meter.fps(1.0) > 0


def test_fps_meter_requires_two_samples() -> None:
    meter = FpsMeter()
    assert meter.fps(0.0) == 0.0
    meter.tick(1.0)
    assert meter.fps(1.0) == 0.0


def test_fps_meter_trims_old_samples() -> None:
    meter = FpsMeter(window_seconds=1.0)
    meter.tick(0.0)
    meter.tick(0.5)
    meter.tick(1.0)
    assert meter.fps(5.0) == 0.0  # all samples outside the rolling window


def test_rolling_stats() -> None:
    stats = RollingStats(maxlen=10)
    for value in (10, 10, 10, 10):
        stats.add(value)
    assert stats.average() == pytest.approx(10.0)
    assert stats.percentile(0.95) == pytest.approx(10.0)
    assert stats.jitter() == pytest.approx(0.0)
    assert RollingStats().percentile(0.95) == 0.0


def test_bgra_to_bgr_channel_order() -> None:
    frame = np.zeros((2, 2, 4), dtype=np.uint8)
    frame[:, :, 0] = 30  # B
    frame[:, :, 1] = 20  # G
    frame[:, :, 2] = 10  # R
    frame[:, :, 3] = 255  # A
    bgr = bgra_to_bgr(frame)
    assert bgr.shape == (2, 2, 3)
    assert tuple(int(v) for v in bgr[0, 0]) == (30, 20, 10)
    assert bgr.flags["C_CONTIGUOUS"]


def test_region_validation_rejects_tiny_and_missing() -> None:
    assert coerce_region({"x": 0, "y": 0, "w": 5, "h": 100}) is None
    assert coerce_region({"x": 0, "y": 0, "w": 100, "h": 100}) == {
        "x": 0,
        "y": 0,
        "w": 100,
        "h": 100,
    }
    assert coerce_region("nope") is None


def test_region_within_virtual_screen() -> None:
    bounds = {"left": -1920, "top": 0, "width": 3840, "height": 1080}
    assert region_within({"x": -100, "y": 10, "w": 200, "h": 200}, bounds)
    assert not region_within({"x": 3000, "y": 10, "w": 900, "h": 200}, bounds)
    assert not region_within({"x": -2000, "y": 0, "w": 100, "h": 100}, bounds)


def test_regions_intersect() -> None:
    from utils.validation import regions_intersect

    a = {"x": 0, "y": 0, "w": 100, "h": 100}
    assert regions_intersect(a, {"x": 50, "y": 50, "w": 100, "h": 100})
    assert regions_intersect(a, {"x": -40, "y": 20, "w": 60, "h": 20})
    assert not regions_intersect(a, {"x": 100, "y": 0, "w": 50, "h": 50})
    assert not regions_intersect(a, {"x": 0, "y": 120, "w": 50, "h": 50})


def test_probe_environment_returns_session_info() -> None:
    info = probe_environment()
    assert info.backend
    assert info.os_name
    assert isinstance(info.monitors, list)
    if info.capture_ok:
        assert len(info.monitors) >= 2
        assert info.monitor_count >= 1
    else:
        assert info.detail  # failures must carry an actionable explanation


def test_screenshot_once_returns_real_frame() -> None:
    info = probe_environment()
    if not info.capture_ok or not info.monitors:
        pytest.skip("Screen capture unavailable in this environment")
    monitor = info.monitors[1]
    region = {
        "x": int(monitor["left"]) + 4,
        "y": int(monitor["top"]) + 4,
        "w": 64,
        "h": 48,
    }
    packet = screenshot_once(region)
    assert packet.frame.shape == (48, 64, 4)
    assert packet.frame.dtype == np.uint8
    assert packet.width == 64 and packet.height == 48
    assert packet.capture_ms > 0
    assert packet.age_seconds() < 2.0
    assert packet.region == region


def test_screenshot_rejects_region_outside_screen() -> None:
    info = probe_environment()
    if not info.capture_ok:
        pytest.skip("Screen capture unavailable in this environment")
    with pytest.raises(CaptureError):
        screenshot_once({"x": 50000, "y": 50000, "w": 300, "h": 300})


def test_capture_worker_streams_frames_and_stops(qtbot) -> None:
    info = probe_environment()
    if not info.capture_ok or not info.monitors:
        pytest.skip("Screen capture unavailable in this environment")
    monitor = info.monitors[1]
    region = {
        "x": int(monitor["left"]) + 4,
        "y": int(monitor["top"]) + 4,
        "w": 40,
        "h": 30,
    }
    worker = CaptureWorker(region, target_fps=12)
    frames: list = []
    states: list[str] = []
    worker.frame_ready.connect(frames.append)
    worker.state_changed.connect(states.append)

    worker.start()
    try:
        qtbot.waitUntil(lambda: len(frames) >= 2, timeout=5000)
        assert "RUNNING" in states
        assert worker.state == "RUNNING"

        first = frames[0]
        assert first.frame.shape == (30, 40, 4)
        assert first.capture_ms > 0
        # Timestamps must be real observation times, not synthetic ticks.
        assert time.perf_counter() - first.monotonic_ts < 5.0

        worker.pause()
        qtbot.waitUntil(lambda: worker.state == "PAUSED", timeout=3000)
        count_at_pause = len(frames)
        qtbot.wait(200)
        assert len(frames) <= count_at_pause + 1
    finally:
        worker.stop()
        finished = worker.wait(3000)
        worker.deleteLater()
    assert finished
    assert worker.state == "STOPPED"


def test_capture_worker_rejects_invalid_region() -> None:
    with pytest.raises(ValueError):
        CaptureWorker({"x": 0, "y": 0, "w": 2, "h": 2}, target_fps=15)
