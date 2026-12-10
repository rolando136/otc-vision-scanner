"""Current-price line detection and suppression for Pocket Option charts.

The current-price line is a thin horizontal line that extends from the latest
forming candle. It moves vertically with live market price and can pass through
previously completed candles, contaminating their geometry measurements.

This module detects the line and provides a cleaned mask that excludes price
line pixels while preserving genuine candle pixels.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class PriceLine:
    """Detected current-price line."""

    y: int  # Vertical position in frame coordinates
    x_start: int  # Left boundary
    x_end: int  # Right boundary
    thickness: int  # Height in pixels
    confidence: float  # Detection confidence (0.0 to 1.0)
    color_type: str  # "bull" or "bear"


MIN_LINE_LENGTH = 50  # Minimum horizontal extent to be considered a price line
MAX_LINE_THICKNESS = 3  # Maximum height for a price line
MIN_LINE_CONFIDENCE = 0.6  # Minimum confidence to suppress


def detect_price_line(
    bgr: np.ndarray,
    bull_mask: np.ndarray,
    bear_mask: np.ndarray,
) -> PriceLine | None:
    """Detect the horizontal current-price line.

    Strategy:
    1. Look for thin horizontal structures with high pixel density
    2. Key characteristic: extends across most of the chart width
    3. Distinguish from vertical candle structures by aspect ratio
    4. Must be 1-3 pixels thick vertically

    Args:
        bgr: Source frame in BGR format
        bull_mask: Boolean mask of bullish (green) pixels
        bear_mask: Boolean mask of bearish (red) pixels

    Returns:
        PriceLine if detected with sufficient confidence, None otherwise
    """
    if bgr.size == 0 or bull_mask.size == 0 or bear_mask.size == 0:
        return None

    height, width = bgr.shape[:2]
    if width < MIN_LINE_LENGTH or height < 10:
        return None

    # Combine bull and bear masks
    colored = bull_mask | bear_mask

    # Find horizontal pixel density per row
    row_density = colored.sum(axis=1)  # Pixels per row

    # Look for rows with exceptionally high horizontal density
    # A price line will have significantly more pixels than typical candle rows
    threshold = width * 0.3  # At least 30% of chart width
    
    candidates: list[tuple[int, int, int, str]] = []  # (y_start, y_end, extent, color_type)

    y = 0
    while y < height:
        if row_density[y] >= threshold:
            # Found a row with high density - potential price line
            y_start = y
            y_end = y

            # Extend downward while density remains high (for multi-pixel thick lines)
            while y_end + 1 < height and row_density[y_end + 1] >= threshold:
                y_end += 1

            thickness = y_end - y_start + 1

            # Only consider thin structures (price lines are typically 1-3 pixels thick)
            if thickness <= MAX_LINE_THICKNESS:
                # Measure actual horizontal extent
                line_region = colored[y_start : y_end + 1, :]
                horizontal_profile = line_region.any(axis=0)
                horizontal_extent = horizontal_profile.sum()

                if horizontal_extent >= MIN_LINE_LENGTH:
                    # Determine color type
                    bull_pixels = bull_mask[y_start : y_end + 1, :].sum()
                    bear_pixels = bear_mask[y_start : y_end + 1, :].sum()
                    color_type = "bull" if bull_pixels >= bear_pixels else "bear"

                    # Additional check: ensure it's actually horizontal, not just candles
                    # A true price line should have high continuity
                    x_indices = np.flatnonzero(horizontal_profile)
                    if x_indices.size > 0:
                        span = int(x_indices[-1]) - int(x_indices[0]) + 1
                        continuity = horizontal_extent / span if span > 0 else 0.0
                        
                        # Price line should be fairly continuous (>50%)
                        if continuity > 0.5:
                            candidates.append((y_start, y_end, horizontal_extent, color_type))

            y = y_end + 1
        else:
            y += 1

    if not candidates:
        return None

    # Select the longest horizontal structure as the most likely price line
    best = max(candidates, key=lambda c: c[2])  # Sort by horizontal extent
    y_start, y_end, extent, color_type = best

    # Find actual left and right boundaries
    line_region = colored[y_start : y_end + 1, :]
    horizontal_profile = line_region.any(axis=0)
    x_indices = np.flatnonzero(horizontal_profile)

    if x_indices.size == 0:
        return None

    x_start = int(x_indices[0])
    x_end = int(x_indices[-1])

    # Calculate confidence based on:
    # - Length relative to chart width (longer = higher confidence)
    # - Thinness (thinner = higher confidence it's a line, not a body)
    # - Horizontal continuity (more continuous = higher confidence)
    length_ratio = extent / width
    thickness = y_end - y_start + 1
    thinness_score = 1.0 - (thickness - 1) / MAX_LINE_THICKNESS

    # Check horizontal continuity
    expected_length = x_end - x_start + 1
    continuity = extent / expected_length if expected_length > 0 else 0.0

    confidence = (0.5 * length_ratio + 0.2 * thinness_score + 0.3 * continuity)
    confidence = max(0.0, min(1.0, confidence))

    if confidence < MIN_LINE_CONFIDENCE:
        return None

    # Use the middle row as the representative Y position
    y_middle = (y_start + y_end) // 2

    return PriceLine(
        y=y_middle,
        x_start=x_start,
        x_end=x_end,
        thickness=thickness,
        confidence=round(confidence, 3),
        color_type=color_type,
    )


def create_suppressed_masks(
    bull_mask: np.ndarray,
    bear_mask: np.ndarray,
    price_line: PriceLine | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Create cleaned bull/bear masks with price line pixels removed.

    Strategy: Remove pixels only in the horizontal extent of the price line,
    preserving pixels outside the line region. This prevents the line from
    contaminating candle measurements.

    Args:
        bull_mask: Original boolean mask of bullish pixels
        bear_mask: Original boolean mask of bearish pixels
        price_line: Detected price line, or None

    Returns:
        Tuple of (cleaned_bull_mask, cleaned_bear_mask)
    """
    if price_line is None or price_line.confidence < MIN_LINE_CONFIDENCE:
        return bull_mask.copy(), bear_mask.copy()

    # Create copies to avoid modifying originals
    cleaned_bull = bull_mask.copy()
    cleaned_bear = bear_mask.copy()

    # Calculate the vertical range to suppress (with 1-pixel margin for safety)
    y_start = max(0, price_line.y - price_line.thickness)
    y_end = min(bull_mask.shape[0] - 1, price_line.y + price_line.thickness)

    # Only suppress in the horizontal extent of the line
    x_start = price_line.x_start
    x_end = min(price_line.x_end, bull_mask.shape[1] - 1)

    # Suppress the line region
    cleaned_bull[y_start : y_end + 1, x_start : x_end + 1] = False
    cleaned_bear[y_start : y_end + 1, x_start : x_end + 1] = False

    return cleaned_bull, cleaned_bear
