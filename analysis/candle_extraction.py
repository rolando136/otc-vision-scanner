"""Candle extraction from a detected Pocket Option chart plot.

Candles are identified by saturated bull/bear colors, grouped into columns,
measured geometrically (wick extremes, body box) and scored for coherence. All
values are pixel observations: the module never invents a candle that was not
visible, and it reports merged/cut candles instead of hiding them.

Pixel y grows downward, so a candle's ``high_y`` is its smallest y and
``low_y`` its largest y.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from analysis.chart_detection import ChartBounds, as_bgr
from analysis.price_line_detection import detect_price_line, create_suppressed_masks

MIN_SATURATION = 80
MIN_VALUE = 55
BULL_COLOR = "bull"
BEAR_COLOR = "bear"


@dataclass(frozen=True)
class Candle:
    """One extracted candle in frame-local pixel coordinates."""

    x0: int
    x1: int
    high_y: int
    low_y: int
    body_top: int
    body_bottom: int
    open_y: int
    close_y: int
    direction: str
    split: bool
    purity: float
    solidity: float

    @property
    def width(self) -> int:
        return self.x1 - self.x0 + 1

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def body_height(self) -> int:
        return self.body_bottom - self.body_top + 1

    @property
    def range_height(self) -> int:
        return self.low_y - self.high_y + 1


@dataclass(frozen=True)
class CandleSeries:
    candles: tuple[Candle, ...]
    pitch: float
    regularity: float
    purity: float
    quality: float
    splits: int
    issues: tuple[str, ...] = ()

    @property
    def count(self) -> int:
        return len(self.candles)

    @property
    def usable(self) -> bool:
        return self.count >= 3 and self.quality >= 45.0


def _empty_series(issues: tuple[str, ...]) -> CandleSeries:
    return CandleSeries(
        candles=(),
        pitch=0.0,
        regularity=0.0,
        purity=0.0,
        quality=0.0,
        splits=0,
        issues=issues,
    )


def _color_masks(bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Bull/bear masks using channel dominance (robust to antialiasing)."""
    blue = bgr[:, :, 0].astype(np.int16)
    green = bgr[:, :, 1].astype(np.int16)
    red = bgr[:, :, 2].astype(np.int16)
    bright = (blue + green + red) >= (3 * MIN_VALUE)
    bull = (green > red + 20) & (green >= blue + 5) & bright
    bear = (red > green + 25) & (red >= blue + 5) & bright
    return bull, bear


def color_masks(bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Public bull/bear masks for a BGR image (frame or plot crop).

    Exposed so the reconstruction checker measures exactly the same colors the
    extractor used.
    """
    return _color_masks(bgr)


def _groups(active: np.ndarray, max_gap: int = 1) -> list[tuple[int, int]]:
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


def _median(values: list[float]) -> float:
    return float(np.median(values)) if values else 0.0


def _split_widths(width: int, parts: int) -> list[tuple[int, int]]:
    """Split ``width`` columns into ``parts`` near-equal segments (inclusive)."""
    edges = np.linspace(0, width, parts + 1)
    bounds = [int(round(value)) for value in edges]
    segments: list[tuple[int, int]] = []
    for left, right in zip(bounds[:-1], bounds[1:]):
        if right - left >= 1:
            segments.append((left, right - 1))
    return segments


def _largest_run(flags: np.ndarray) -> tuple[int, int] | None:
    best: tuple[int, int] | None = None
    start: int | None = None
    for index, value in enumerate(flags):
        if value and start is None:
            start = index
        elif not value and start is not None:
            if best is None or index - start > best[1] - best[0] + 1:
                best = (start, index - 1)
            start = None
    if start is not None and (best is None or len(flags) - start > best[1] - best[0] + 1):
        best = (start, len(flags) - 1)
    return best


def _measure_candle(
    bull: np.ndarray,
    bear: np.ndarray,
    x0: int,
    x1: int,
    *,
    split: bool,
    offset_x: int,
    offset_y: int,
) -> Candle | None:
    width = x1 - x0 + 1
    if width < 1:
        return None
    bull_crop = bull[:, x0 : x1 + 1]
    bear_crop = bear[:, x0 : x1 + 1]
    rows = np.flatnonzero(bull_crop.any(axis=1) | bear_crop.any(axis=1))
    if rows.size == 0:
        return None
    top = int(rows[0])
    bottom = int(rows[-1])

    counts = bull_crop.sum(axis=1).astype(np.int32) + bear_crop.sum(axis=1).astype(np.int32)
    body_threshold = max(2, int(round(0.5 * width)))
    body_flags = counts >= body_threshold
    run = _largest_run(body_flags[top : bottom + 1])
    if run is None:
        # Degenerate candle: body collapsed to the densest row.
        densest = top + int(np.argmax(counts[top : bottom + 1]))
        body_top = body_bottom = densest
    else:
        body_top = top + run[0]
        body_bottom = top + run[1]

    bull_pixels = int(bull_crop[top : bottom + 1].sum())
    bear_pixels = int(bear_crop[top : bottom + 1].sum())
    total = bull_pixels + bear_pixels
    purity = (max(bull_pixels, bear_pixels) / total) if total else 0.0
    direction = BULL_COLOR if bull_pixels >= bear_pixels else BEAR_COLOR

    if direction == BULL_COLOR:
        open_y, close_y = body_bottom, body_top
    else:
        open_y, close_y = body_top, body_bottom

    box_rows = body_bottom - body_top + 1
    filled = int(counts[body_top : body_bottom + 1].clip(max=width).sum())
    solidity = filled / float(max(1, width * box_rows))

    return Candle(
        x0=int(offset_x + x0),
        x1=int(offset_x + x1),
        high_y=int(offset_y + top),
        low_y=int(offset_y + bottom),
        body_top=int(offset_y + body_top),
        body_bottom=int(offset_y + body_bottom),
        open_y=int(offset_y + open_y),
        close_y=int(offset_y + close_y),
        direction=direction,
        split=split,
        purity=round(float(purity), 3),
        solidity=round(float(min(1.0, solidity)), 3),
    )


def extract_candles(frame: np.ndarray, bounds: ChartBounds) -> CandleSeries:
    """Extract visible candles inside ``bounds``. Never raises on blank charts."""
    bgr = as_bgr(frame)
    height, width = bgr.shape[:2]
    x0 = max(0, int(bounds.x))
    y0 = max(0, int(bounds.y))
    x1 = min(width, int(bounds.x + bounds.w))
    y1 = min(height, int(bounds.y + bounds.h))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return _empty_series(("plot rectangle is too small to analyze",))

    crop = bgr[y0:y1, x0:x1]
    bull_raw, bear_raw = _color_masks(crop)
    
    # Detect and suppress the current-price line to prevent geometry contamination
    price_line = detect_price_line(crop, bull_raw, bear_raw)
    bull, bear = create_suppressed_masks(bull_raw, bear_raw, price_line)
    
    colored = bull | bear
    active_columns = colored.any(axis=0)
    groups = _groups(active_columns)
    if not groups:
        return _empty_series(("no bull/bear candle colors inside the plot",))

    widths = [b - a + 1 for a, b in groups]
    centers = [(a + b) / 2.0 for a, b in groups]
    
    # SMART FILTER: Remove thin groups that are likely moving average lines (not candles)
    # Moving averages are typically 1-3 pixels wide, real candles are 5+ pixels wide
    MIN_CANDLE_WIDTH = 4  # Minimum width for a real candle body
    filtered_groups = []
    filtered_widths = []
    filtered_centers = []
    for (a, b), w, c in zip(groups, widths, centers):
        if w >= MIN_CANDLE_WIDTH:  # Keep only groups wide enough to be candles
            filtered_groups.append((a, b))
            filtered_widths.append(w)
            filtered_centers.append(c)
    
    # If filtering removed everything, fall back to original (better than nothing)
    if not filtered_groups:
        filtered_groups = groups
        filtered_widths = widths
        filtered_centers = centers
    
    groups = filtered_groups
    widths = filtered_widths
    centers = filtered_centers
    
    diffs = [
        centers[i] - centers[i - 1]
        for i in range(1, len(centers))
        if centers[i] - centers[i - 1] > 0
    ]
    median_width = _median([float(w) for w in widths])
    pitch = _median(diffs) if diffs else median_width * 1.5
    if pitch <= 0:
        pitch = max(2.0, median_width)

    # Split groups that almost certainly contain touching candles.
    segments: list[tuple[int, int, bool]] = []
    for (a, b), group_width in zip(groups, widths):
        parts = 1
        if pitch > 0 and group_width > 1.5 * pitch:
            parts = max(2, int(round(group_width / pitch)))
        if parts <= 1:
            segments.append((a, b, False))
        else:
            for left, right in _split_widths(group_width, parts):
                segments.append((a + left, a + right, True))

    candles: list[Candle] = []
    for a, b, split in segments:
        candle = _measure_candle(
            bull, bear, a, b, split=split, offset_x=x0, offset_y=y0
        )
        if candle is not None:
            candles.append(candle)
    if not candles:
        return _empty_series(("candle-color pixels were found but no candle could be measured",))

    # Refine pitch from final centers when enough candles exist.
    final_centers = [c.center_x for c in candles]
    final_diffs = [
        final_centers[i] - final_centers[i - 1]
        for i in range(1, len(final_centers))
        if final_centers[i] - final_centers[i - 1] > 1.0
    ]
    if final_diffs:
        pitch = _median(final_diffs)
    regularity = 0.0
    if len(final_diffs) >= 2 and pitch > 0:
        deviation = float(np.median(np.abs(np.asarray(final_diffs) - pitch))) / pitch
        regularity = max(0.0, min(1.0, 1.0 - deviation * 2.0))

    purity = float(np.mean([c.purity for c in candles]))
    splits = sum(1 for c in candles if c.split)
    split_ratio = splits / len(candles)
    count_score = min(len(candles), 30) / 30.0
    quality = 100.0 * (
        0.35 * regularity + 0.25 * purity + 0.20 * count_score + 0.20 * (1.0 - split_ratio)
    )

    issues: list[str] = []
    if len(candles) < 3:
        issues.append("fewer than 3 candles detected")
    if splits:
        issues.append(f"{splits} merged candle group(s) were split by estimate")
    if regularity and regularity < 0.6:
        issues.append("irregular candle spacing")
    if purity < 0.8:
        issues.append("mixed candle colors inside single bodies")
    if not regularity:
        issues.append("candle spacing could not be estimated")

    return CandleSeries(
        candles=tuple(candles),
        pitch=round(float(pitch), 2),
        regularity=round(float(regularity), 3),
        purity=round(purity, 3),
        quality=round(float(max(0.0, min(100.0, quality))), 1),
        splits=splits,
        issues=tuple(issues),
    )
