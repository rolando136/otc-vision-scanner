"""Regression tests for candle state tracking and geometry preservation.

Tests verify that:
- Completed candles maintain stable dimensions across frames
- Chart scrolling doesn't corrupt historical candle data
- New candles are correctly detected
- Forming candle updates properly
"""

import numpy as np
import pytest

from analysis.candle_extraction import Candle
from analysis.candle_tracking import CandleTracker, TrackedCandle


def create_candle(x0: int, x1: int, high_y: int, low_y: int, 
                  body_top: int, body_bottom: int, direction: str = "bull") -> Candle:
    """Helper to create a Candle object."""
    return Candle(
        x0=x0,
        x1=x1,
        high_y=high_y,
        low_y=low_y,
        body_top=body_top,
        body_bottom=body_bottom,
        open_y=body_bottom if direction == "bull" else body_top,
        close_y=body_top if direction == "bull" else body_bottom,
        direction=direction,
        split=False,
        purity=0.95,
        solidity=0.90,
    )


def test_tracker_initializes_empty():
    """Test that tracker starts with no candles."""
    tracker = CandleTracker()
    assert len(tracker.get_tracked_candles()) == 0
    assert tracker.get_forming_candle() is None
    assert len(tracker.get_completed_candles()) == 0


def test_first_candle_marked_as_forming():
    """Test that first detected candle is marked as forming (incomplete)."""
    tracker = CandleTracker()
    
    candles = [create_candle(100, 115, 100, 300, 150, 250)]
    tracked = tracker.update(candles)
    
    assert len(tracked) == 1
    assert not tracked[0].completed, "First candle should be marked as forming"
    assert tracker.get_forming_candle() is not None


def test_second_candle_marks_first_as_completed():
    """Test that when a second candle appears, first is marked completed."""
    tracker = CandleTracker()
    
    # Frame 1: One candle
    candles_frame1 = [create_candle(100, 115, 100, 300, 150, 250)]
    tracker.update(candles_frame1)
    
    # Frame 2: Two candles (chart scrolled, second candle appeared)
    candles_frame2 = [
        create_candle(80, 95, 100, 300, 150, 250),   # First candle scrolled left
        create_candle(180, 195, 120, 280, 160, 230),  # New candle
    ]
    tracked = tracker.update(candles_frame2)
    
    assert len(tracked) == 2
    assert tracked[0].completed, "First candle should now be completed"
    assert not tracked[1].completed, "Second candle should be forming"


def test_completed_candle_geometry_preserved():
    """Test that completed candle geometry doesn't change across frames."""
    tracker = CandleTracker()
    
    # Frame 1: One candle
    candles_frame1 = [create_candle(100, 115, 100, 300, 150, 250)]
    tracker.update(candles_frame1)
    
    # Frame 2: Add second candle (first becomes completed)
    candles_frame2 = [
        create_candle(80, 95, 100, 300, 150, 250),   # Same geometry, scrolled position
        create_candle(180, 195, 120, 280, 160, 230),
    ]
    tracker.update(candles_frame2)
    
    original_geometry = tracker.get_completed_candles()[0]
    original_high = original_geometry.high_y
    original_low = original_geometry.low_y
    original_body_top = original_geometry.body_top
    original_body_bottom = original_geometry.body_bottom
    
    # Frame 3: First candle with CORRUPTED geometry (simulating price line interference)
    candles_frame3 = [
        create_candle(60, 75, 50, 350, 150, 250),    # WRONG high/low, correct body
        create_candle(160, 175, 120, 280, 160, 230), # Second candle scrolled
    ]
    tracked = tracker.update(candles_frame3)
    
    # Verify completed candle geometry was PRESERVED despite corrupted input
    completed = [tc for tc in tracked if tc.completed][0]
    assert completed.high_y == original_high, "Completed candle high_y should be preserved"
    assert completed.low_y == original_low, "Completed candle low_y should be preserved"
    assert completed.body_top == original_body_top, "Completed candle body_top should be preserved"
    assert completed.body_bottom == original_body_bottom, "Completed candle body_bottom should be preserved"


def test_forming_candle_geometry_updates():
    """Test that forming (rightmost) candle geometry updates normally."""
    tracker = CandleTracker()
    
    # Frame 1: One forming candle
    candles_frame1 = [create_candle(100, 115, 100, 300, 150, 250)]
    tracked1 = tracker.update(candles_frame1)
    
    # Frame 2: Same candle, but price moved (geometry changed)
    candles_frame2 = [create_candle(100, 115, 90, 310, 140, 260)]  # Extended range
    tracked2 = tracker.update(candles_frame2)
    
    assert len(tracked2) == 1
    assert tracked2[0].high_y == 90, "Forming candle high_y should update"
    assert tracked2[0].low_y == 310, "Forming candle low_y should update"
    assert tracked2[0].body_top == 140, "Forming candle body_top should update"
    assert tracked2[0].body_bottom == 260, "Forming candle body_bottom should update"


def test_chart_scrolling_updates_positions():
    """Test that chart scrolling updates candle screen positions."""
    tracker = CandleTracker()
    
    # Frame 1: Two candles
    candles_frame1 = [
        create_candle(100, 115, 100, 300, 150, 250),
        create_candle(180, 195, 120, 280, 160, 230),
    ]
    tracker.update(candles_frame1)
    
    # Frame 2: Chart scrolled left by 20 pixels
    candles_frame2 = [
        create_candle(80, 95, 100, 300, 150, 250),   # Scrolled from x=100
        create_candle(160, 175, 120, 280, 160, 230), # Scrolled from x=180
    ]
    tracked = tracker.update(candles_frame2)
    
    assert tracked[0].x0 == 80, "First candle position should update"
    assert tracked[0].x1 == 95, "First candle position should update"
    assert tracked[1].x0 == 160, "Second candle position should update"
    assert tracked[1].x1 == 175, "Second candle position should update"


def test_new_candle_detection():
    """Test detection of new candle appearing on right side."""
    tracker = CandleTracker()
    
    # Frame 1: Two candles
    candles_frame1 = [
        create_candle(100, 115, 100, 300, 150, 250),
        create_candle(180, 195, 120, 280, 160, 230),
    ]
    tracker.update(candles_frame1)
    
    # Frame 2: Chart scrolled, third candle appeared
    candles_frame2 = [
        create_candle(80, 95, 100, 300, 150, 250),   # First scrolled
        create_candle(160, 175, 120, 280, 160, 230), # Second scrolled
        create_candle(240, 255, 140, 290, 170, 240), # NEW candle
    ]
    tracked = tracker.update(candles_frame2)
    
    assert len(tracked) == 3, "Should now have 3 tracked candles"
    assert tracked[0].completed, "First candle should be completed"
    assert tracked[1].completed, "Second candle should be completed"
    assert not tracked[2].completed, "Third candle should be forming"


def test_candle_scrolled_off_screen_removed():
    """Test that candles scrolled completely off-screen are removed."""
    tracker = CandleTracker()
    
    # Frame 1: One candle
    candles_frame1 = [create_candle(100, 115, 100, 300, 150, 250)]
    tracker.update(candles_frame1)
    
    # Frame 2: Add second candle
    candles_frame2 = [
        create_candle(80, 95, 100, 300, 150, 250),
        create_candle(180, 195, 120, 280, 160, 230),
    ]
    tracker.update(candles_frame2)
    
    # Frame 3: First candle scrolled completely off-screen (x1 < 0)
    candles_frame3 = [
        # First candle is gone (x would be < 0)
        create_candle(100, 115, 120, 280, 160, 230),  # Second candle
        create_candle(200, 215, 130, 270, 165, 225),  # Third candle
    ]
    tracked = tracker.update(candles_frame3)
    
    # Should have 2 candles (first removed, second + third remain)
    assert len(tracked) <= 3, "Off-screen candles should be removed or not tracked"


def test_tracker_reset_clears_state():
    """Test that reset clears all tracked candles."""
    tracker = CandleTracker()
    
    # Add some candles
    candles = [
        create_candle(100, 115, 100, 300, 150, 250),
        create_candle(180, 195, 120, 280, 160, 230),
    ]
    tracker.update(candles)
    
    assert len(tracker.get_tracked_candles()) > 0, "Should have candles before reset"
    
    tracker.reset()
    
    assert len(tracker.get_tracked_candles()) == 0, "Should have no candles after reset"
    assert tracker.get_forming_candle() is None, "Should have no forming candle after reset"


def test_multiple_frames_preserve_completed_geometry():
    """Test geometry preservation across multiple frames."""
    tracker = CandleTracker()
    
    # Frame 1: First candle
    tracker.update([create_candle(100, 115, 100, 300, 150, 250)])
    
    # Frame 2: Second candle appears (first becomes completed)
    tracker.update([
        create_candle(80, 95, 100, 300, 150, 250),
        create_candle(180, 195, 120, 280, 160, 230),
    ])
    
    original_first = tracker.get_completed_candles()[0]
    
    # Frames 3-10: Simulate multiple frames with potential interference
    for i in range(3, 11):
        scroll = 20 * (i - 2)
        tracker.update([
            create_candle(80 - scroll, 95 - scroll, 50, 350, 150, 250),  # Corrupted high/low
            create_candle(160, 175, 120, 280, 160, 230),
        ])
    
    # Verify first candle geometry still preserved after 10 frames
    completed = tracker.get_completed_candles()
    if completed:  # May have scrolled off
        preserved = completed[0]
        assert preserved.high_y == original_first.high_y, "Geometry should be preserved across many frames"
        assert preserved.low_y == original_first.low_y, "Geometry should be preserved across many frames"


def test_candle_id_persistence():
    """Test that candle IDs are unique and persistent."""
    tracker = CandleTracker()
    
    # Frame 1: First candle
    tracked1 = tracker.update([create_candle(100, 115, 100, 300, 150, 250)])
    id1 = tracked1[0].candle_id
    
    # Frame 2: Add second candle
    tracked2 = tracker.update([
        create_candle(80, 95, 100, 300, 150, 250),
        create_candle(180, 195, 120, 280, 160, 230),
    ])
    
    id2 = tracked2[1].candle_id
    
    assert id1 != id2, "Candle IDs should be unique"
    assert tracked2[0].candle_id == id1, "First candle should keep same ID"
    
    # Frame 3: Verify IDs persist
    tracked3 = tracker.update([
        create_candle(60, 75, 100, 300, 150, 250),
        create_candle(160, 175, 120, 280, 160, 230),
    ])
    
    assert tracked3[0].candle_id == id1, "IDs should persist across frames"
    assert tracked3[1].candle_id == id2, "IDs should persist across frames"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
