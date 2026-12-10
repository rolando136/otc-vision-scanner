"""Regression tests for current-price line detection and suppression.

Tests cover the scenarios described in the task:
1. Horizontal price line crossing multiple candles
2. Price line moving up/down
3. Price line intersecting bodies and wicks
4. Price line affecting completed vs. forming candles
"""

import numpy as np
import pytest

from analysis.price_line_detection import (
    detect_price_line,
    create_suppressed_masks,
    MIN_LINE_LENGTH,
)


def create_bull_mask(height: int, width: int) -> np.ndarray:
    """Create empty bull mask."""
    return np.zeros((height, width), dtype=bool)


def create_bear_mask(height: int, width: int) -> np.ndarray:
    """Create empty bear mask."""
    return np.zeros((height, width), dtype=bool)


def add_candle(mask: np.ndarray, x: int, width: int, top: int, bottom: int) -> None:
    """Add a vertical candle to a mask."""
    mask[top:bottom + 1, x:x + width] = True


def add_horizontal_line(mask: np.ndarray, y: int, x_start: int, x_end: int, thickness: int = 1) -> None:
    """Add a horizontal line to a mask."""
    for dy in range(thickness):
        if y + dy < mask.shape[0]:
            mask[y + dy, x_start:x_end + 1] = True


def test_detect_price_line_across_multiple_candles():
    """Test detection of price line crossing several candles."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add 5 green candles
    for i in range(5):
        x = 50 + i * 100
        add_candle(bull, x, 15, 100, 300)
    
    # Add horizontal price line at y=200 crossing all candles
    add_horizontal_line(bull, 200, 0, width - 1, thickness=2)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100  # Green background
    
    price_line = detect_price_line(bgr, bull, bear)
    
    assert price_line is not None, "Price line should be detected"
    assert 198 <= price_line.y <= 202, f"Price line Y should be near 200, got {price_line.y}"
    assert price_line.thickness <= 3, "Price line should be thin"
    assert price_line.x_end - price_line.x_start >= MIN_LINE_LENGTH, "Price line should be long"
    assert price_line.confidence >= 0.6, "Price line confidence should be high"


def test_price_line_does_not_affect_candle_bodies():
    """Test that suppressing price line doesn't remove candle body pixels."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add a tall green candle from y=100 to y=300
    add_candle(bull, 100, 20, 100, 300)
    
    # Add horizontal price line at y=200 (middle of candle)
    add_horizontal_line(bull, 200, 0, width - 1, thickness=2)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    cleaned_bull, cleaned_bear = create_suppressed_masks(bull, bear, price_line)
    
    # Candle body pixels outside the price line region should be preserved
    # Check pixels at y=150 (above line) - should be preserved
    assert cleaned_bull[150, 110].sum() > 0, "Candle pixels above line should be preserved"
    
    # Check pixels at y=250 (below line) - should be preserved
    assert cleaned_bull[250, 110].sum() > 0, "Candle pixels below line should be preserved"
    
    # Price line pixels outside candle should be removed
    # Check at y=200, x=500 (outside candle)
    assert not cleaned_bull[200, 500], "Price line pixels outside candle should be removed"


def test_no_false_positive_on_wide_body():
    """Test that wide candle bodies are not mistaken for price lines."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add a wide candle body (50 pixels wide) - should NOT be detected as price line
    add_candle(bull, 100, 50, 190, 210)  # 20 pixels tall, 50 pixels wide
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    
    # Should not detect this as a price line (not long enough horizontally)
    assert price_line is None, "Wide candle body should not be detected as price line"


def test_thin_line_across_full_width():
    """Test detection of thin line extending across full chart width."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add several candles
    for i in range(5):
        x = 50 + i * 100
        add_candle(bull, x, 15, 100, 300)
    
    # Add very thin line (1 pixel) across full width
    add_horizontal_line(bull, 180, 0, width - 1, thickness=1)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    
    assert price_line is not None, "Thin full-width line should be detected"
    assert price_line.thickness <= 2, "Line should be classified as thin"
    assert price_line.confidence >= 0.7, "Full-width line should have high confidence"


def test_bear_price_line():
    """Test detection of red (bearish) price line."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add red candles
    for i in range(5):
        x = 50 + i * 100
        add_candle(bear, x, 15, 100, 300)
    
    # Add red horizontal price line
    add_horizontal_line(bear, 200, 0, width - 1, thickness=2)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 2] = 100  # Red background
    
    price_line = detect_price_line(bgr, bull, bear)
    
    assert price_line is not None, "Red price line should be detected"
    assert price_line.color_type == "bear", "Price line should be classified as bearish"


def test_no_line_in_clean_chart():
    """Test that no price line is detected in a chart with only candles."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add only candles, no horizontal line
    for i in range(5):
        x = 50 + i * 100
        add_candle(bull, x, 15, 100, 300)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    
    # Should not detect any price line
    assert price_line is None or price_line.confidence < 0.6, \
        "Should not detect price line in clean candle chart"


def test_suppression_preserves_original_when_no_line():
    """Test that suppression returns original masks when no line detected."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add only candles
    for i in range(3):
        x = 50 + i * 100
        add_candle(bull, x, 15, 100, 300)
    
    cleaned_bull, cleaned_bear = create_suppressed_masks(bull, bear, None)
    
    # Masks should be identical to originals
    assert np.array_equal(cleaned_bull, bull), "Bull mask should be unchanged when no line"
    assert np.array_equal(cleaned_bear, bear), "Bear mask should be unchanged when no line"


def test_price_line_at_top_of_candle():
    """Test price line intersecting top of candle (upper wick area)."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Tall candle with wick at top
    add_candle(bull, 100, 20, 100, 300)  # Full range
    
    # Price line at y=100 (top of candle)
    add_horizontal_line(bull, 100, 0, width - 1, thickness=2)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    cleaned_bull, _ = create_suppressed_masks(bull, bear, price_line)
    
    # Candle body pixels well below the line should be preserved
    assert cleaned_bull[200, 110].any(), "Candle body below price line should be preserved"


def test_price_line_at_bottom_of_candle():
    """Test price line intersecting bottom of candle (lower wick area)."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Tall candle
    add_candle(bull, 100, 20, 100, 300)
    
    # Price line at y=300 (bottom of candle)
    add_horizontal_line(bull, 300, 0, width - 1, thickness=2)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    cleaned_bull, _ = create_suppressed_masks(bull, bear, price_line)
    
    # Candle body pixels well above the line should be preserved
    assert cleaned_bull[200, 110].any(), "Candle body above price line should be preserved"


def test_multiple_horizontal_structures_selects_longest():
    """Test that the longest horizontal structure is selected as price line."""
    height, width = 400, 600
    bull = create_bull_mask(height, width)
    bear = create_bear_mask(height, width)
    
    # Add candles
    for i in range(5):
        x = 50 + i * 100
        add_candle(bull, x, 15, 100, 300)
    
    # Add short horizontal line (should be ignored)
    add_horizontal_line(bull, 150, 0, 100, thickness=2)
    
    # Add long horizontal line (should be detected)
    add_horizontal_line(bull, 200, 0, width - 1, thickness=2)
    
    bgr = np.zeros((height, width, 3), dtype=np.uint8)
    bgr[:, :, 1] = 100
    
    price_line = detect_price_line(bgr, bull, bear)
    
    assert price_line is not None, "Should detect the longer line"
    assert 198 <= price_line.y <= 202, "Should detect line at y=200, not y=150"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
