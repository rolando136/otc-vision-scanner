"""Shared builders for Phase 4 observation tests.

These helpers use the synthetic chart and the real vision pipeline; no market
data and no fabricated candles are involved.
"""

from __future__ import annotations

from datetime import datetime, timezone

from analysis.observations import Observation, build_observation
from analysis.pipeline import CalibrationSpec, ChartAnalysis, analyze_frame
from analysis.quality import DataQuality, assess_quality
from analysis.reconstruction import ReconstructionReport, compare_reconstruction
from tests.synthetic import make_chart
from vision.screen_capture import CaptureStats

REGION = {"x": 0, "y": 0, "w": 640, "h": 400}


def healthy_stats(**overrides) -> CaptureStats:
    values = {
        "frames": 120,
        "measured_fps": 15.0,
        "target_fps": 15,
        "avg_capture_ms": 4.0,
        "p95_capture_ms": 6.0,
        "jitter_ms": 0.8,
        "missed_schedule": 0,
        "last_frame_age_s": 0.03,
        "state": "RUNNING",
    }
    values.update(overrides)
    return CaptureStats(**values)


def calibrated_analysis() -> tuple[ChartAnalysis, ReconstructionReport]:
    frame, _ = make_chart()
    analysis = analyze_frame(
        frame,
        spec=CalibrationSpec(
            price_top=1.1,
            price_bottom=1.09,
            expected_size=(640, 400),
        ),
    )
    report = compare_reconstruction(frame, analysis)
    assert report is not None
    return analysis, report


def uncalibrated_analysis() -> tuple[ChartAnalysis, ReconstructionReport]:
    frame, _ = make_chart()
    analysis = analyze_frame(frame)
    report = compare_reconstruction(frame, analysis)
    assert report is not None
    return analysis, report


def make_observation(
    analysis: ChartAnalysis | None = None,
    report: ReconstructionReport | None = None,
    *,
    quality: DataQuality | None = None,
    session_id: str = "session-test",
    frame_index: int = 1,
    captured_at: datetime | None = None,
    monotonic_ts: float = 123.0,
    region: dict[str, int] | None = REGION,
) -> Observation:
    if analysis is None:
        analysis, report = calibrated_analysis()
    if report is None:
        raise ValueError("A reconstruction report is required for an observation.")
    if quality is None:
        quality = assess_quality(analysis, report=report, stats=healthy_stats())
    return build_observation(
        analysis,
        session_id=session_id,
        captured_at=captured_at or datetime.now(timezone.utc),
        quality=quality,
        report=report,
        frame_index=frame_index,
        monotonic_ts=monotonic_ts,
        region=region,
    )
