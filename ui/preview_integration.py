"""Live capture preview enhancements - integration helper.

This module provides helper functions to integrate the enhanced preview system
with chart detection status, manual region selection, and diagnostic overlays
into the existing OTC Vision Scanner dashboard.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QImage

from ui.enhanced_preview import DetectionStatus, EnhancedPreviewWidget, PreviewControlPanel

if TYPE_CHECKING:
    from analysis.chart_detection import ChartBounds
    from analysis.quality import DataQuality


def compute_detection_status(
    bounds: ChartBounds | None,
    quality: DataQuality | None,
    calibrated: bool,
) -> DetectionStatus:
    """Determine detection status from chart bounds and data quality.
    
    GREEN (SUCCESS): Chart detected, bounds confident, quality good
    YELLOW (PARTIAL): Chart detected but needs verification
    RED (MISSING): No chart or unreliable detection
    """
    if bounds is None:
        return DetectionStatus.MISSING
    
    # Confidence threshold: 0.70+ is success, 0.30-0.70 is partial
    if bounds.confidence >= 0.70:
        # Also check data quality if available
        if quality is not None and quality.score < 70.0:
            return DetectionStatus.PARTIAL
        return DetectionStatus.SUCCESS
    elif bounds.confidence >= 0.30:
        return DetectionStatus.PARTIAL
    else:
        return DetectionStatus.MISSING


def create_enhanced_preview_panel() -> tuple[EnhancedPreviewWidget, PreviewControlPanel]:
    """Create enhanced preview widget and control panel.
    
    Returns:
        (preview_widget, control_panel) tuple
    """
    preview = EnhancedPreviewWidget()
    controls = PreviewControlPanel()
    
    # Wire control panel to preview
    controls.pauseToggled.connect(preview.set_paused)
    controls.modeChanged.connect(preview.set_mode)
    controls.candleOverlayToggled.connect(preview.set_candle_overlay_enabled)
    
    return preview, controls
