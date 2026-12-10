"""Candle state tracking and geometry preservation.

This module maintains candle identity across frames and distinguishes between:
- Completed candles: Geometry is immutable once confirmed closed
- Forming candle: Geometry updates continuously with live price

The tracker handles:
- Chart horizontal scrolling (candles move left as new ones appear)
- Candle identity persistence across screen position changes
- Geometry preservation for completed candles
- New candle detection
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import numpy as np


@dataclass(frozen=True)
class TrackedCandle:
    """A candle with identity and state tracking."""
    
    # Unique identifier (assigned when first detected)
    candle_id: int
    
    # Current screen position (mutable - changes with chart scrolling)
    x0: int
    x1: int
    
    # Immutable geometry (preserved once completed)
    high_y: int
    low_y: int
    body_top: int
    body_bottom: int
    open_y: int
    close_y: int
    direction: str
    
    # State flags
    completed: bool  # True if candle is closed/historical
    split: bool
    purity: float
    solidity: float
    
    # Tracking metadata
    first_seen_frame: int
    last_updated_frame: int
    screen_position_stable: bool  # False if position changed recently
    
    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2.0
    
    @property
    def width(self) -> int:
        return self.x1 - self.x0 + 1


class CandleTracker:
    """Tracks candle identity and preserves completed candle geometry."""
    
    def __init__(self) -> None:
        self._next_id = 1
        self._tracked: list[TrackedCandle] = []
        self._frame_number = 0
        self._last_rightmost_x = None  # Track chart scrolling
        
    def reset(self) -> None:
        """Clear all tracked candles (use when chart resets or capture restarts)."""
        self._next_id = 1
        self._tracked = []
        self._frame_number = 0
        self._last_rightmost_x = None
    
    def update(
        self,
        extracted_candles: list[Any],  # List of Candle objects from extraction
        tolerance_px: int = 10,
    ) -> list[TrackedCandle]:
        """Update tracker with newly extracted candles.
        
        Strategy:
        1. Detect chart scrolling (horizontal displacement)
        2. Match extracted candles to existing tracked candles by position
        3. For completed candles: preserve geometry, update only screen position
        4. For forming candle (rightmost): update geometry
        5. Detect new candles appearing
        
        Args:
            extracted_candles: Candles extracted from current frame
            tolerance_px: Position tolerance for matching candles
            
        Returns:
            Updated list of tracked candles
        """
        self._frame_number += 1
        
        if not extracted_candles:
            return self._tracked
        
        # Detect chart scrolling by comparing positions of previously tracked candles
        # with current extracted candles (not by rightmost position which changes when new candles appear)
        scroll_offset = 0
        if self._tracked and extracted_candles:
            # Find the best match between any tracked candle and extracted candle
            # to determine scroll offset
            for tracked in self._tracked:
                for extracted in extracted_candles:
                    # Check if this could be the same candle
                    candidate_offset = tracked.x0 - extracted.x0
                    # Verify this offset makes sense for other candles too
                    if abs(candidate_offset) <= 30:  # Reasonable scroll range
                        scroll_offset = candidate_offset
                        break
                if scroll_offset != 0:
                    break

        # Apply scroll offset to existing tracked candles
        if scroll_offset != 0 and self._tracked:
            self._tracked = [
                replace(
                    tc,
                    x0=tc.x0 - scroll_offset,
                    x1=tc.x1 - scroll_offset,
                    screen_position_stable=False,
                )
                for tc in self._tracked
            ]
        
        # Match extracted candles to tracked candles
        matched_ids = set()
        updated_tracked = []
        
        # Identify the rightmost extracted candle (the forming candle)
        rightmost_candle = max(extracted_candles, key=lambda c: c.x1) if extracted_candles else None
        
        for extracted in extracted_candles:
            is_forming = (extracted is rightmost_candle)
            
            # Find matching tracked candle by horizontal position
            match = None
            best_distance = float('inf')
            
            for tracked in self._tracked:
                if tracked.candle_id in matched_ids:
                    continue
                
                # Calculate horizontal distance
                distance = abs(tracked.center_x - extracted.center_x)
                
                if distance <= tolerance_px and distance < best_distance:
                    match = tracked
                    best_distance = distance
            
            if match is not None:
                # Update existing tracked candle
                matched_ids.add(match.candle_id)
                
                if match.completed:
                    # Completed candle: preserve geometry, update only position
                    updated = replace(
                        match,
                        x0=extracted.x0,
                        x1=extracted.x1,
                        last_updated_frame=self._frame_number,
                        screen_position_stable=True,
                    )
                else:
                    # Forming candle: update everything
                    updated = replace(
                        match,
                        x0=extracted.x0,
                        x1=extracted.x1,
                        high_y=extracted.high_y,
                        low_y=extracted.low_y,
                        body_top=extracted.body_top,
                        body_bottom=extracted.body_bottom,
                        open_y=extracted.open_y,
                        close_y=extracted.close_y,
                        direction=extracted.direction,
                        purity=extracted.purity,
                        solidity=extracted.solidity,
                        last_updated_frame=self._frame_number,
                        # Mark as completed if it's no longer the rightmost
                        completed=not is_forming,
                    )
                
                updated_tracked.append(updated)
            else:
                # New candle detected
                new_tracked = TrackedCandle(
                    candle_id=self._next_id,
                    x0=extracted.x0,
                    x1=extracted.x1,
                    high_y=extracted.high_y,
                    low_y=extracted.low_y,
                    body_top=extracted.body_top,
                    body_bottom=extracted.body_bottom,
                    open_y=extracted.open_y,
                    close_y=extracted.close_y,
                    direction=extracted.direction,
                    completed=not is_forming,
                    split=extracted.split,
                    purity=extracted.purity,
                    solidity=extracted.solidity,
                    first_seen_frame=self._frame_number,
                    last_updated_frame=self._frame_number,
                    screen_position_stable=True,
                )
                self._next_id += 1
                updated_tracked.append(new_tracked)
        
        # Remove tracked candles that scrolled off-screen (left edge < 0)
        self._tracked = [tc for tc in updated_tracked if tc.x1 >= 0]
        
        return self._tracked
    
    def get_tracked_candles(self) -> list[TrackedCandle]:
        """Return current list of tracked candles."""
        return self._tracked.copy()
    
    def get_forming_candle(self) -> TrackedCandle | None:
        """Return the currently forming (rightmost, incomplete) candle."""
        incomplete = [tc for tc in self._tracked if not tc.completed]
        return max(incomplete, key=lambda tc: tc.x1) if incomplete else None
    
    def get_completed_candles(self) -> list[TrackedCandle]:
        """Return all completed (historical) candles."""
        return [tc for tc in self._tracked if tc.completed]
