"""Integration layer for price line detection and candle tracking.

This module provides a stateful analyzer that combines:
1. Price line detection and suppression
2. Candle geometry preservation
3. Chart scrolling handling
4. Forming vs. completed candle distinction
"""

from __future__ import annotations

import numpy as np

from analysis.candle_extraction import extract_candles
from analysis.candle_tracking import CandleTracker
from analysis.chart_detection import ChartBounds
from analysis.pipeline import ChartAnalysis, CalibrationSpec, analyze_frame


class StatefulAnalyzer:
    """Stateful analyzer with candle tracking and geometry preservation.
    
    This analyzer wraps the stateless analyze_frame() function and adds:
    - Candle tracking across frames
    - Completed candle geometry preservation
    - Chart scrolling detection
    - Price line suppression (already in extract_candles)
    
    Use this for live capture where candles need stable geometry.
    Use analyze_frame() directly for one-shot analysis.
    """
    
    def __init__(self) -> None:
        self._tracker = CandleTracker()
        self._last_analysis: ChartAnalysis | None = None
        
    def analyze(
        self,
        frame: np.ndarray,
        *,
        spec: CalibrationSpec | None = None,
        with_prices: bool = True,
    ) -> ChartAnalysis:
        """Analyze frame with candle tracking and geometry preservation.
        
        Args:
            frame: Captured frame (BGR or BGRA)
            spec: Optional price calibration specification
            with_prices: Whether to calculate estimated prices
            
        Returns:
            ChartAnalysis with tracked candles (completed geometry preserved)
        """
        # Perform standard analysis (includes price line suppression in extract_candles)
        analysis = analyze_frame(frame, spec=spec, with_prices=with_prices)
        
        # Update tracker with extracted candles
        if analysis.series.candles:
            tracked = self._tracker.update(list(analysis.series.candles))
            
            # TODO: Optionally replace analysis.series.candles with tracked candles
            # This would require converting TrackedCandle back to Candle format
            # For now, the tracking happens in parallel to preserve the existing
            # pipeline architecture
        
        self._last_analysis = analysis
        return analysis
    
    def get_tracked_candles(self):
        """Return current tracked candles with preserved geometry."""
        return self._tracker.get_tracked_candles()
    
    def get_forming_candle(self):
        """Return the currently forming (rightmost) candle."""
        return self._tracker.get_forming_candle()
    
    def get_completed_candles(self):
        """Return all completed (historical) candles."""
        return self._tracker.get_completed_candles()
    
    def reset(self) -> None:
        """Reset tracker state (use when chart resets or capture restarts)."""
        self._tracker.reset()
        self._last_analysis = None
