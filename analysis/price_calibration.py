"""Linear price calibration for a chart screenshot.

Phase 2 has no OCR dependency. Absolute prices come from the two axis values
the user reads at the top and bottom of the detected plot. The mapping is
linear and is reported as *estimated*, with its pixel resolution, so the app
never presents a fabricated exact price.

All anchor y values are frame-local pixels; fractions in the range 0..1 are
resolved against a detected plot rectangle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from analysis.chart_detection import ChartBounds

MIN_ANCHOR_SEPARATION_PX = 20
MAX_PRICE = 1e12


class CalibrationError(ValueError):
    """Raised when price anchors cannot define a sane linear scale."""


@dataclass(frozen=True)
class PriceCalibration:
    """price = price_top + (y - y_top) * slope, with slope < 0."""

    y_top: float
    price_top: float
    y_bottom: float
    price_bottom: float
    source: str = "manual-axis"

    def __post_init__(self) -> None:
        values = (self.y_top, self.price_top, self.y_bottom, self.price_bottom)
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            raise CalibrationError("Calibration anchors must be finite numbers.")
        if self.y_bottom - self.y_top < MIN_ANCHOR_SEPARATION_PX:
            raise CalibrationError(
                "The two price anchors are too close together in the image; "
                f"they must span at least {MIN_ANCHOR_SEPARATION_PX} px."
            )
        if not (0 < self.price_bottom < self.price_top <= MAX_PRICE):
            raise CalibrationError(
                "The top price must be greater than the bottom price, and both "
                "must be positive."
            )

    @classmethod
    def from_fractions(
        cls,
        bounds: ChartBounds,
        *,
        price_top: float,
        price_bottom: float,
        top_fraction: float = 0.0,
        bottom_fraction: float = 1.0,
        source: str = "manual-axis",
    ) -> "PriceCalibration":
        top_fraction = max(0.0, min(1.0, float(top_fraction)))
        bottom_fraction = max(0.0, min(1.0, float(bottom_fraction)))
        if bottom_fraction <= top_fraction:
            raise CalibrationError("The bottom anchor must be below the top anchor.")
        y_top = bounds.y + top_fraction * max(1, bounds.h - 1)
        y_bottom = bounds.y + bottom_fraction * max(1, bounds.h - 1)
        return cls(
            y_top=float(y_top),
            price_top=float(price_top),
            y_bottom=float(y_bottom),
            price_bottom=float(price_bottom),
            source=source,
        )

    @property
    def slope(self) -> float:
        """Price change per pixel (negative: price falls as y grows)."""
        return (self.price_bottom - self.price_top) / (self.y_bottom - self.y_top)

    @property
    def price_per_pixel(self) -> float:
        return abs(self.slope)

    @property
    def pixels_per_price_unit(self) -> float:
        slope = abs(self.slope)
        return (1.0 / slope) if slope > 0 else 0.0

    @property
    def span_prices(self) -> float:
        return self.price_top - self.price_bottom

    def price_at(self, y: float) -> float:
        return self.price_top + (float(y) - self.y_top) * self.slope

    def y_at(self, price: float) -> float:
        return self.y_top + (float(price) - self.price_top) / self.slope

    def uncertainty(self, pixels: float = 1.0) -> float:
        """Price uncertainty for a measurement error of ``pixels`` pixels."""
        return self.price_per_pixel * max(0.0, float(pixels))

    def describe(self) -> str:
        return (
            f"{self.price_bottom:.6g} to {self.price_top:.6g} "
            f"\u00b7 {self.price_per_pixel:.3g}/px (estimated)"
        )

    def to_dict(self) -> dict[str, float | str]:
        return {
            "y_top": self.y_top,
            "price_top": self.price_top,
            "y_bottom": self.y_bottom,
            "price_bottom": self.price_bottom,
            "source": self.source,
        }
