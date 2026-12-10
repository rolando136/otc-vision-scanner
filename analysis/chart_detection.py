"""Chart plot-area detection for Pocket Option OTC screenshots.

The detector never assumes a fixed layout. It looks for two kinds of evidence
inside the captured pixels:

* thin neutral gridlines that span the plotting area, and
* saturated candle-colored pixels.

A rectangle that is consistent with both is preferred. When only candle colors
are found, their bounding box is used with a small margin and a lower
confidence. ``ChartBounds.confidence`` is a structural confidence, not a
probability and not a price claim.

All coordinates are frame-local physical pixels of the captured image.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

MIN_PLOT_WIDTH = 24
MIN_PLOT_HEIGHT = 24
MIN_PLOT_AREA_FRACTION = 0.04


class ChartDetectionError(ValueError):
    """Raised for an unusable input frame (not for a chart that was not found)."""


def as_bgr(frame: np.ndarray) -> np.ndarray:
    """Return a contiguous BGR view for BGRA, BGR or grayscale input."""
    if not isinstance(frame, np.ndarray) or frame.size == 0:
        raise ChartDetectionError("Empty frame")
    if frame.ndim == 2:
        return cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    if frame.ndim != 3:
        raise ChartDetectionError(f"Unsupported frame shape {frame.shape}")
    channels = int(frame.shape[2])
    if channels == 4:
        return np.ascontiguousarray(frame[:, :, :3])
    if channels == 3:
        return frame
    raise ChartDetectionError(f"Unsupported channel count {channels}")


@dataclass(frozen=True)
class ChartBounds:
    """Detected plotting rectangle in frame-local pixels."""

    x: int
    y: int
    w: int
    h: int
    method: str
    confidence: float
    grid_x: tuple[int, ...] = ()
    grid_y: tuple[int, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.w // 2, self.y + self.h // 2)

    @property
    def usable(self) -> bool:
        return self.confidence >= 0.30

    def as_rect(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.w, self.h)


def _background_color(bgr: np.ndarray) -> np.ndarray:
    """Median color of a 2 px border ring. The chart usually fills the frame."""
    border = max(1, min(3, min(bgr.shape[:2]) // 80))
    edges = np.concatenate(
        (
            bgr[:border].reshape(-1, 3),
            bgr[-border:].reshape(-1, 3),
            bgr[:, :border].reshape(-1, 3),
            bgr[:, -border:].reshape(-1, 3),
        )
    )
    return np.median(edges, axis=0)


def _saturation(bgr_or_gray: np.ndarray) -> np.ndarray:
    if bgr_or_gray.ndim == 2:
        gray = bgr_or_gray
        return np.zeros_like(gray, dtype=np.uint8)
    hsv = cv2.cvtColor(bgr_or_gray, cv2.COLOR_BGR2HSV)
    return hsv[:, :, 1]


def _saturated_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return (hsv[:, :, 1] >= 90) & (hsv[:, :, 2] >= 55)


def _cluster_centers(
    mask: np.ndarray, scores: np.ndarray, *, max_width: int, max_gap: int = 1
) -> list[tuple[int, float]]:
    """Group a 1-D boolean mask into thin clusters; return (center, strength)."""
    groups: list[tuple[int, int]] = []
    start: int | None = None
    last = -10
    for index, active in enumerate(mask):
        if active:
            if start is None:
                start = index
            last = index
        elif start is not None and index - last > max_gap:
            groups.append((start, last))
            start = None
    if start is not None:
        groups.append((start, last))

    result: list[tuple[int, float]] = []
    for first, final in groups:
        if final - first + 1 > max_width:
            continue
        center = (first + final) // 2
        strength = float(scores[first : final + 1].max())
        result.append((center, strength))
    return result


def _grid_positions(
    scores: np.ndarray, *, min_fraction: float, max_thin: int
) -> list[int]:
    if scores.size < 3:
        return []
    peak = float(np.percentile(scores, 99.5))
    if peak < min_fraction:
        return []
    threshold = max(min_fraction, peak * 0.55)
    mask = scores >= threshold
    clusters = _cluster_centers(mask, scores, max_width=max_thin)
    positions: list[int] = []
    for center, _strength in clusters:
        if not positions or center - positions[-1] > 2:
            positions.append(center)
        else:
            # Keep the stronger of two adjacent detections.
            if scores[center] > scores[positions[-1]]:
                positions[-1] = center
    return positions


def _spacing_regularity(positions: list[int]) -> float:
    if len(positions) < 3:
        return 0.0
    diffs = np.diff(np.asarray(positions, dtype=np.float64))
    diffs = diffs[diffs > 0]
    if diffs.size < 2:
        return 0.0
    median = float(np.median(diffs))
    if median <= 0:
        return 0.0
    deviation = float(np.median(np.abs(diffs - median))) / median
    return max(0.0, min(1.0, 1.0 - deviation * 2.0))


def _column_groups(active: np.ndarray, max_gap: int = 1) -> list[tuple[int, int]]:
    groups: list[tuple[int, int]] = []
    start: int | None = None
    last = -10
    for index, is_active in enumerate(active):
        if is_active:
            if start is None:
                start = index
            last = index
        elif start is not None and index - last > max_gap:
            groups.append((start, last))
            start = None
    if start is not None:
        groups.append((start, last))
    return groups


def _candle_mask_extents(
    candle_mask: np.ndarray,
) -> tuple[int, int, int, int, list[tuple[int, int]]] | None:
    column_sums = candle_mask.sum(axis=0)
    row_sums = candle_mask.sum(axis=1)
    columns = np.flatnonzero(column_sums > 0)
    rows = np.flatnonzero(row_sums > 0)
    if columns.size == 0 or rows.size == 0:
        return None
    groups = _column_groups(column_sums > 0)
    return (
        int(columns[0]),
        int(columns[-1]),
        int(rows[0]),
        int(rows[-1]),
        groups,
    )


def detect_chart(frame: np.ndarray) -> ChartBounds | None:
    """Detect the chart plotting area. Returns ``None`` when nothing is found."""
    bgr = as_bgr(frame)
    height, width = bgr.shape[:2]
    if width < 32 or height < 32:
        return None

    background = _background_color(bgr)
    background_gray = float(
        0.114 * background[0] + 0.587 * background[1] + 0.299 * background[2]
    )
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    saturation = _saturation(bgr)
    bright = gray > (background_gray + 6.0)
    neutral = saturation < 80
    line_mask = (bright & neutral).astype(np.float32)
    column_scores = line_mask.mean(axis=0)
    row_scores = line_mask.mean(axis=1)

    max_thin_x = max(2, int(round(width * 0.008)))
    max_thin_y = max(2, int(round(height * 0.008)))
    grid_x = _grid_positions(column_scores, min_fraction=0.28, max_thin=max_thin_x)
    grid_y = _grid_positions(row_scores, min_fraction=0.28, max_thin=max_thin_y)

    candle_mask = _saturated_mask(bgr)
    extents = _candle_mask_extents(candle_mask)
    if not grid_x and not grid_y and extents is None:
        return None

    notes: list[str] = []
    candle_groups: list[tuple[int, int]] = []
    candle_regularity = 0.0
    if extents is not None:
        cx0, cx1, cy0, cy1, candle_groups = extents
        if len(candle_groups) >= 3:
            centers = [(a + b) // 2 for a, b in candle_groups]
            candle_regularity = _spacing_regularity(centers)
        notes.append(f"{len(candle_groups)} candle-color clusters")
    else:
        notes.append("no candle colors detected")

    # Preferred bounds: outer gridlines. Guard against a lone axis line.
    grid_method = len(grid_x) >= 2 and len(grid_y) >= 2
    if grid_method:
        x0, x1 = grid_x[0], grid_x[-1]
        y0, y1 = grid_y[0], grid_y[-1]
        method = "gridlines"
        if extents is not None:
            # If candles extend beyond the strongest gridlines, grow to them.
            if cx0 < x0 - 6:
                x0 = cx0 - 4
            if cx1 > x1 + 6:
                x1 = cx1 + 4
            if cy0 < y0 - 6:
                y0 = cy0 - 4
            if cy1 > y1 + 6:
                y1 = cy1 + 4
    elif extents is not None:
        x0, x1 = cx0 - 4, cx1 + 4
        y0, y1 = cy0 - 4, cy1 + 4
        method = "candle-extent"
    else:
        # Gridlines only; use their envelope.
        if len(grid_x) >= 2:
            x0, x1 = grid_x[0], grid_x[-1]
        else:
            return None
        if len(grid_y) >= 2:
            y0, y1 = grid_y[0], grid_y[-1]
        else:
            return None
        method = "gridline-envelope"

    x0 = max(0, int(x0))
    y0 = max(0, int(y0))
    x1 = min(width - 1, int(x1))
    y1 = min(height - 1, int(y1))
    plot_w = x1 - x0 + 1
    plot_h = y1 - y0 + 1
    if plot_w < MIN_PLOT_WIDTH or plot_h < MIN_PLOT_HEIGHT:
        return None
    if plot_w * plot_h < MIN_PLOT_AREA_FRACTION * width * height:
        return None

    confidence = 0.10
    if len(grid_x) >= 3 and len(grid_y) >= 3:
        confidence += 0.30
        notes.append(f"{len(grid_x)} vertical / {len(grid_y)} horizontal gridlines")
    elif len(grid_x) >= 2 and len(grid_y) >= 2:
        confidence += 0.16
        notes.append("partial gridline structure")
    if candle_groups:
        if len(candle_groups) >= 5:
            confidence += 0.25
        elif len(candle_groups) >= 3:
            confidence += 0.15
    if candle_regularity >= 0.75:
        confidence += 0.10
    if plot_w * plot_h >= 0.30 * width * height:
        confidence += 0.10
    if _spacing_regularity(grid_x) >= 0.7 or _spacing_regularity(grid_y) >= 0.7:
        confidence += 0.05
    confidence = round(min(0.95, max(0.0, confidence)), 3)

    if method == "candle-extent":
        notes.append("bounds from candle extents (gridlines not detected)")
    if confidence < 0.30:
        notes.append("low structural confidence")

    return ChartBounds(
        x=x0,
        y=y0,
        w=plot_w,
        h=plot_h,
        method=method,
        confidence=confidence,
        grid_x=tuple(grid_x),
        grid_y=tuple(grid_y),
        notes=tuple(notes),
    )
