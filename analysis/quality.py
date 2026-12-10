"""Data-quality validation for per-frame chart observations.

A confluence score is not a data-quality score: this module asks only whether
the app could see the chart well enough to record an honest observation. Every
check is explicit, so a suppressed or degraded frame can say *why*.

The aggregate score is a weighted checklist (0–100), never a win probability.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from analysis.pipeline import ChartAnalysis
from analysis.reconstruction import ReconstructionReport

GOOD_THRESHOLD = 80.0
DEGRADED_THRESHOLD = 60.0

MIN_DETECTION_CONFIDENCE = 0.10  # Lowered to 10% to support custom chart styles like Pocket Option
MIN_CANDLES = 3
MIN_EXTRACTION_QUALITY = 45.0
MIN_REGULARITY = 0.60
MIN_PURITY = 0.85
MIN_FPS = 9.5
MAX_FRAME_AGE_S = 1.0


@dataclass(frozen=True)
class QualityCheck:
    key: str
    label: str
    passed: bool
    value: str
    detail: str = ""


@dataclass(frozen=True)
class DataQuality:
    """Weighted observation-quality verdict for one frame."""

    score: float
    level: str
    checks: tuple[QualityCheck, ...]
    usable: bool
    reasons: tuple[str, ...] = ()

    @property
    def good(self) -> bool:
        return self.level == "good"

    def describe(self) -> str:
        return f"data quality {self.score:.0f}/100 \u00b7 {self.level}"

    def flag(self) -> str:
        return self.level.upper()


def _capture_factor(stats: Any, latency_threshold_ms: int) -> tuple[float, str, str, bool]:
    if stats is None:
        return 0.0, "no capture stats", "live capture statistics are unavailable", False
    state = str(getattr(stats, "state", "") or "")
    fps = float(getattr(stats, "measured_fps", 0.0) or 0.0)
    age = getattr(stats, "last_frame_age_s", None)
    p95 = float(getattr(stats, "p95_capture_ms", 0.0) or 0.0)
    running = state == "RUNNING"
    age_ok = age is None or float(age) <= MAX_FRAME_AGE_S
    latency_ok = p95 <= max(1, latency_threshold_ms)
    ok = running and fps >= MIN_FPS and age_ok and latency_ok
    value = f"{fps:.1f} FPS"
    if age is not None:
        value += f" \u00b7 {float(age) * 1000:.0f} ms age"
    value += f" \u00b7 p95 {p95:.1f} ms"
    detail = ""
    if not running:
        detail = "capture is not running"
    elif fps < MIN_FPS:
        detail = f"capture rate {fps:.1f} FPS is below {MIN_FPS:.1f}"
    elif not age_ok:
        detail = "capture frame age exceeds 1 second"
    elif not latency_ok:
        detail = f"capture p95 latency exceeds {latency_threshold_ms} ms"

    fps_factor = min(1.0, fps / 10.0) if running else 0.0
    age_factor = 1.0 if age is None else max(0.0, min(1.0, 1.5 - float(age)))
    latency_factor = (
        1.0
        if p95 <= 0
        else max(
            0.0,
            min(1.0, 1.0 - max(0.0, p95 - latency_threshold_ms) / (latency_threshold_ms * 2)),
        )
    )
    factor = fps_factor * age_factor * latency_factor
    return factor, value, detail, ok


def assess_quality(
    analysis: ChartAnalysis,
    *,
    report: ReconstructionReport | None = None,
    stats: Any = None,
    latency_threshold_ms: int = 250,
) -> DataQuality:
    """Score how trustworthy the current frame's observation is."""
    bounds = analysis.bounds
    series = analysis.series
    confidence = bounds.confidence if bounds is not None else 0.0
    count = series.count
    calibrated = analysis.calibration is not None

    detection_ok = bounds is not None and confidence >= MIN_DETECTION_CONFIDENCE
    count_ok = count >= MIN_CANDLES
    extraction_ok = series.quality >= MIN_EXTRACTION_QUALITY
    regularity_ok = series.regularity >= MIN_REGULARITY
    purity_ok = series.purity >= MIN_PURITY
    splits_ok = series.splits == 0
    fidelity_ok = report is not None and report.usable
    suppressed_ok = not analysis.suppressed
    capture_factor, capture_value, capture_detail, capture_ok = _capture_factor(
        stats, latency_threshold_ms
    )

    checks = (
        QualityCheck(
            "detection",
            "Chart detected",
            detection_ok,
            f"{confidence * 100:.0f}% structural" if bounds is not None else "no plot",
            "" if detection_ok else "chart detection confidence is below 30%",
        ),
        QualityCheck(
            "candles",
            "Enough candles",
            count_ok,
            f"{count} visible",
            "" if count_ok else "fewer than 3 candles were measured",
        ),
        QualityCheck(
            "extraction",
            "Extraction quality",
            extraction_ok,
            f"{series.quality:.0f}/100",
            "" if extraction_ok else "candle extraction quality is below 45/100",
        ),
        QualityCheck(
            "spacing",
            "Regular spacing",
            regularity_ok,
            f"{series.regularity * 100:.0f}%",
            "" if regularity_ok else "candle spacing is irregular",
        ),
        QualityCheck(
            "purity",
            "Color purity",
            purity_ok,
            f"{series.purity * 100:.0f}%",
            "" if purity_ok else "mixed candle colors inside bodies",
        ),
        QualityCheck(
            "splits",
            "No split groups",
            splits_ok,
            f"{series.splits} split",
            "" if splits_ok else "merged candle groups were split by estimate",
        ),
        QualityCheck(
            "fidelity",
            "Reconstruction fit",
            fidelity_ok,
            f"{report.score:.0f}/100" if report is not None else "not checked",
            "" if fidelity_ok else "reconstruction fidelity is below the validation gate",
        ),
        QualityCheck(
            "calibration",
            "Price axis",
            calibrated,
            "estimated axis" if calibrated else "pixels only",
            "" if calibrated else "prices are unavailable (pixel units)",
        ),
        QualityCheck(
            "capture",
            "Capture health",
            capture_ok,
            capture_value,
            capture_detail,
        ),
        QualityCheck(
            "analysis",
            "Analysis active",
            suppressed_ok,
            "active" if suppressed_ok else "suppressed",
            "" if suppressed_ok else "analysis is suppressed for this frame",
        ),
    )

    score = 100.0 * (
        0.18 * (min(1.0, confidence / 0.60) if bounds is not None else 0.0)
        + 0.12 * min(1.0, count / 5.0)
        + 0.18 * (series.quality / 100.0)
        + 0.08 * series.regularity
        + 0.07 * series.purity
        + 0.05 * (1.0 - series.splits / max(1, count))
        + 0.14 * ((report.score / 100.0) if report is not None else 0.5)
        + 0.06 * (1.0 if calibrated else 0.35)
        + 0.12 * capture_factor
    )
    score = round(max(0.0, min(100.0, score)), 1)

    usable = (
        suppressed_ok
        and detection_ok
        and count_ok
        and extraction_ok
        and report is not None
        and report.usable
        and capture_ok
        and score >= DEGRADED_THRESHOLD
    )

    if not usable:
        level = "poor" if score < DEGRADED_THRESHOLD else "degraded"
    elif score >= GOOD_THRESHOLD:
        level = "good"
    else:
        level = "degraded"

    reasons = tuple(check.detail for check in checks if not check.passed and check.detail)
    return DataQuality(
        score=score,
        level=level,
        checks=checks,
        usable=usable,
        reasons=reasons,
    )
