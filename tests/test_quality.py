"""Data-quality validation tests.

The quality score measures whether a frame could be measured honestly. It is
not a signal, a forecast or a win probability.
"""

from __future__ import annotations

import numpy as np

from analysis.pipeline import analyze_frame
from analysis.quality import assess_quality
from tests.observation_helpers import (
    calibrated_analysis,
    healthy_stats,
    uncalibrated_analysis,
)


def _check_keys(quality) -> set[str]:
    return {check.key for check in quality.checks}


def test_good_frame_passes_every_gate() -> None:
    analysis, report = calibrated_analysis()
    quality = assess_quality(analysis, report=report, stats=healthy_stats())

    assert quality.usable
    assert quality.level == "good"
    assert quality.score >= 80.0
    assert quality.good
    assert "good" in quality.describe()
    assert quality.flag() == "GOOD"
    assert quality.reasons == ()
    assert _check_keys(quality) == {
        "detection",
        "candles",
        "extraction",
        "spacing",
        "purity",
        "splits",
        "fidelity",
        "calibration",
        "capture",
        "analysis",
    }


def test_blank_frame_is_poor_and_not_usable() -> None:
    frame = np.full((300, 400, 3), 18, dtype=np.uint8)
    analysis = analyze_frame(frame)
    quality = assess_quality(analysis, stats=healthy_stats())

    assert not quality.usable
    assert quality.level == "poor"
    assert quality.score < 60.0
    assert quality.reasons
    assert any(check.key == "detection" and not check.passed for check in quality.checks)


def test_missing_reconstruction_report_blocks_storage() -> None:
    analysis, _ = calibrated_analysis()
    quality = assess_quality(analysis, report=None, stats=healthy_stats())

    assert not quality.usable
    assert any(
        check.key == "fidelity" and not check.passed for check in quality.checks
    )
    assert any("reconstruction" in reason for reason in quality.reasons)


def test_uncalibrated_frame_is_still_storable() -> None:
    analysis, report = uncalibrated_analysis()
    quality = assess_quality(analysis, report=report, stats=healthy_stats())

    assert quality.usable
    assert not analysis.calibration_note.startswith("estimated")
    calibration = next(
        check for check in quality.checks if check.key == "calibration"
    )
    assert not calibration.passed
    assert "pixel" in calibration.value


def test_unhealthy_capture_lowers_quality_and_flags_capture() -> None:
    analysis, report = calibrated_analysis()
    healthy = assess_quality(analysis, report=report, stats=healthy_stats())
    unhealthy = assess_quality(
        analysis,
        report=report,
        stats=healthy_stats(
            measured_fps=4.0,
            last_frame_age_s=3.0,
            p95_capture_ms=700.0,
        ),
    )

    assert unhealthy.score < healthy.score
    assert not unhealthy.usable
    capture = next(check for check in unhealthy.checks if check.key == "capture")
    assert not capture.passed
    assert capture.detail
    assert any("capture" in reason.lower() for reason in unhealthy.reasons)


def test_missing_stats_are_reported_and_block_storage() -> None:
    analysis, report = calibrated_analysis()
    quality = assess_quality(analysis, report=report, stats=None)

    capture = next(check for check in quality.checks if check.key == "capture")
    assert not capture.passed
    assert capture.value == "no capture stats"
    assert not quality.usable
    assert quality.level == "degraded"
