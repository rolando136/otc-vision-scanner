"""Reconstruction fidelity check: idealized candles vs. source pixels.

Phase 3 renders the candles that Phase 2 extracted. Before that view can be
trusted, it is checked against the pixels it came from:

* **coverage** — how much of the source's bull/bear pixels an idealized
  wick+body reconstruction explains;
* **precision** — how much of the reconstruction lands on real candle pixels
  instead of empty chart space;
* **geometry invariants** — candles are ordered, non-overlapping, bodies stay
  inside wick ranges, and spacing matches the estimated pitch.

Circularity is stated honestly: the reconstruction is built from the same
extraction, so coverage/precision measure fidelity of the idealization, not an
independent ground truth. The ordering/containment/spacing checks are genuine
invariants of the output.

All candle coordinates are frame-local pixels; the comparison crops the same
plot rectangle the extractor used.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from analysis.candle_extraction import CandleSeries, color_masks
from analysis.chart_detection import ChartBounds, as_bgr
from analysis.pipeline import ChartAnalysis

MIN_MATCH_SCORE = 70.0
GOOD_COVERAGE = 0.85
GOOD_PRECISION = 0.85


@dataclass(frozen=True)
class CandleMatch:
    """Per-candle fidelity against the source pixels."""

    index: int
    direction: str
    coverage: float
    precision: float
    iou: float
    ok: bool


@dataclass(frozen=True)
class ReconstructionReport:
    """Aggregate fidelity of a reconstructed chart."""

    matches: tuple[CandleMatch, ...]
    coverage: float
    precision: float
    iou: float
    direction_agreement: float
    spacing_error_px: float
    geometry_error_px: float
    order_ok: bool
    containment_ok: bool
    score: float
    calibration_error: float | None = None
    issues: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        return self.score >= MIN_MATCH_SCORE and self.order_ok and self.containment_ok

    @property
    def matched(self) -> int:
        return sum(1 for match in self.matches if match.ok)

    def summary(self) -> str:
        parts = [
            f"fit {self.score:.0f}/100",
            f"coverage {self.coverage * 100:.0f}%",
            f"precision {self.precision * 100:.0f}%",
        ]
        if self.calibration_error is not None:
            parts.append(f"axis \u00b1{self.calibration_error:.3g}/px")
        if not self.usable:
            parts.append("UNVALIDATED")
        return " \u00b7 ".join(parts)


def _reconstruction_mask(
    bounds: ChartBounds,
    series: CandleSeries,
) -> np.ndarray:
    """Paint idealized wicks and bodies in plot-local coordinates."""
    mask = np.zeros((bounds.h, bounds.w), dtype=bool)
    for candle in series.candles:
        left = max(0, candle.x0 - bounds.x)
        right = min(bounds.w - 1, candle.x1 - bounds.x)
        if right < left:
            continue
        body_top = max(0, candle.body_top - bounds.y)
        body_bottom = min(bounds.h - 1, candle.body_bottom - bounds.y)
        high = max(0, candle.high_y - bounds.y)
        low = min(bounds.h - 1, candle.low_y - bounds.y)
        center = (left + right) // 2
        mask[high : low + 1, center] = True
        if body_bottom >= body_top:
            mask[body_top : body_bottom + 1, left : right + 1] = True
    return mask


def _direction_agreement(
    candle,
    bull: np.ndarray,
    bear: np.ndarray,
    bounds: ChartBounds,
) -> bool:
    left = max(0, candle.x0 - bounds.x)
    right = min(bounds.w - 1, candle.x1 - bounds.x)
    top = max(0, candle.body_top - bounds.y)
    bottom = min(bounds.h - 1, candle.body_bottom - bounds.y)
    if right < left or bottom < top:
        return False
    bull_pixels = int(bull[top : bottom + 1, left : right + 1].sum())
    bear_pixels = int(bear[top : bottom + 1, left : right + 1].sum())
    dominant = "bull" if bull_pixels >= bear_pixels else "bear"
    return dominant == candle.direction


def compare_reconstruction(
    frame: np.ndarray,
    analysis: ChartAnalysis,
) -> ReconstructionReport | None:
    """Compare the extracted candles with the source pixels.

    Returns ``None`` when there is nothing to reconstruct. Raises
    ``ChartDetectionError`` (via :func:`as_bgr`) only for unusable frames.
    """
    bounds = analysis.bounds
    series: CandleSeries = analysis.series
    if bounds is None or not series.candles:
        return None

    bgr = as_bgr(frame)
    height, width = bgr.shape[:2]
    x0 = max(0, min(int(bounds.x), width))
    y0 = max(0, min(int(bounds.y), height))
    x1 = max(x0, min(int(bounds.x + bounds.w), width))
    y1 = max(y0, min(int(bounds.y + bounds.h), height))
    crop = bgr[y0:y1, x0:x1]
    if crop.size == 0:
        return None

    bull, bear = color_masks(crop)
    observed = bull | bear
    reconstructed = _reconstruction_mask(bounds, series)
    # Guard if the frame is smaller than the detected bounds.
    if reconstructed.shape != observed.shape:
        fit = np.zeros_like(observed)
        fit[: reconstructed.shape[0], : reconstructed.shape[1]] = reconstructed[
            : observed.shape[0], : observed.shape[1]
        ]
        reconstructed = fit

    observed_pixels = int(observed.sum())
    reconstructed_pixels = int(reconstructed.sum())
    intersection = int((observed & reconstructed).sum())
    union = observed_pixels + reconstructed_pixels - intersection
    coverage = intersection / observed_pixels if observed_pixels else 0.0
    precision = intersection / reconstructed_pixels if reconstructed_pixels else 0.0
    iou = intersection / union if union else 0.0

    matches: list[CandleMatch] = []
    agreement_hits = 0
    for index, candle in enumerate(series.candles):
        left = max(0, candle.x0 - bounds.x)
        right = min(bounds.w - 1, candle.x1 - bounds.x)
        if right < left:
            matches.append(CandleMatch(index, candle.direction, 0.0, 0.0, 0.0, False))
            continue
        observed_i = int(observed[:, left : right + 1].sum())
        reconstructed_i = int(reconstructed[:, left : right + 1].sum())
        intersection_i = int(
            (observed & reconstructed)[:, left : right + 1].sum()
        )
        cov_i = intersection_i / observed_i if observed_i else 0.0
        prec_i = intersection_i / reconstructed_i if reconstructed_i else 0.0
        union_i = observed_i + reconstructed_i - intersection_i
        iou_i = intersection_i / union_i if union_i else 0.0
        ok = cov_i >= 0.75 and prec_i >= 0.75
        if _direction_agreement(candle, bull, bear, bounds):
            agreement_hits += 1
        matches.append(
            CandleMatch(
                index=index,
                direction=candle.direction,
                coverage=round(cov_i, 4),
                precision=round(prec_i, 4),
                iou=round(iou_i, 4),
                ok=ok,
            )
        )

    direction_agreement = agreement_hits / len(matches) if matches else 0.0

    pitch = series.pitch if series.pitch > 0 else 1.0
    diffs = [
        series.candles[i].center_x - series.candles[i - 1].center_x
        for i in range(1, len(series.candles))
    ]
    spacing_error = (
        float(np.median(np.abs(np.asarray(diffs) - pitch))) if diffs else 0.0
    )

    order_ok = all(
        series.candles[i].x0 > series.candles[i - 1].x0
        for i in range(1, len(series.candles))
    )
    containment_overflow = 0
    for candle in series.candles:
        containment_overflow = max(
            containment_overflow,
            candle.high_y - candle.body_top,
            candle.body_bottom - candle.low_y,
        )
    containment_ok = containment_overflow <= 0

    spacing_component = max(0.0, 1.0 - spacing_error / pitch)
    score = 100.0 * (
        0.45 * coverage
        + 0.25 * precision
        + 0.15 * (1.0 if order_ok else 0.0)
        + 0.15 * spacing_component
    )
    score = round(max(0.0, min(99.0, score)), 1)

    calibration_error = (
        analysis.calibration.uncertainty(1.0)
        if analysis.calibration is not None
        else None
    )

    issues: list[str] = []
    if coverage < GOOD_COVERAGE:
        issues.append(
            f"reconstruction explains only {coverage * 100:.0f}% of candle pixels"
        )
    if precision < GOOD_PRECISION:
        issues.append(
            f"{100 - precision * 100:.0f}% of reconstruction lands outside candle colors"
        )
    if not order_ok:
        issues.append("candle order/overlap invariant violated")
    if not containment_ok:
        issues.append("a candle body extends outside its wick range")
    if series.splits:
        issues.append(f"{series.splits} merged candle group(s) split by estimate")
    if direction_agreement < 0.95:
        issues.append(
            f"direction agreement only {direction_agreement * 100:.0f}%"
        )
    if score < MIN_MATCH_SCORE:
        issues.append("reconstruction fidelity is below the validation gate")
    if analysis.calibration is None:
        issues.append("prices uncalibrated; axis is in pixels")

    return ReconstructionReport(
        matches=tuple(matches),
        coverage=round(coverage, 4),
        precision=round(precision, 4),
        iou=round(iou, 4),
        direction_agreement=round(direction_agreement, 4),
        spacing_error_px=round(float(spacing_error), 3),
        geometry_error_px=round(float(max(spacing_error, containment_overflow)), 3),
        order_ok=order_ok,
        containment_ok=containment_ok,
        score=score,
        calibration_error=calibration_error,
        issues=tuple(issues),
    )
