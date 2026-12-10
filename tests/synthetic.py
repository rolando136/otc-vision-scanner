"""Deterministic synthetic chart images for vision tests.

Nothing here is market data: these are drawing primitives with known geometry
used to verify detection and measurement accuracy.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

# Pocket Option-like colors, in OpenCV BGR order.
BULL_BGR = (133, 189, 46)
BEAR_BGR = (80, 83, 239)
BACKGROUND_BGR = (28, 24, 20)
GRID_BGR = (70, 64, 60)
AXIS_TEXT_BGR = (220, 220, 220)


@dataclass(frozen=True)
class SynthCandle:
    center: int
    width: int
    high: int
    low: int
    body_top: int
    body_bottom: int
    direction: str

    @property
    def color(self) -> tuple[int, int, int]:
        return BULL_BGR if self.direction == "bull" else BEAR_BGR


def default_candles(
    plot: tuple[int, int, int, int] = (40, 20, 560, 320),
    *,
    count: int = 8,
    spacing: int = 70,
    body_width: int = 9,
) -> list[SynthCandle]:
    x0, y0, _w, _h = plot
    candles: list[SynthCandle] = []
    for index in range(count):
        center = x0 + 30 + index * spacing
        body_top = y0 + 70 + (index % 5) * 34
        body_height = 28 + (index % 3) * 9
        body_bottom = body_top + body_height
        high = body_top - 14 - (index % 2) * 6
        low = body_bottom + 12 + (index % 3) * 4
        direction = "bull" if index % 2 == 0 else "bear"
        candles.append(
            SynthCandle(
                center=center,
                width=body_width,
                high=high,
                low=low,
                body_top=body_top,
                body_bottom=body_bottom,
                direction=direction,
            )
        )
    return candles


def make_chart(
    *,
    width: int = 640,
    height: int = 400,
    plot: tuple[int, int, int, int] = (40, 20, 560, 320),
    candles: list[SynthCandle] | None = None,
    grid: bool = True,
    labels: bool = True,
) -> tuple[np.ndarray, list[SynthCandle]]:
    x0, y0, w, h = plot
    x1 = x0 + w - 1
    y1 = y0 + h - 1
    frame = np.full((height, width, 3), BACKGROUND_BGR, dtype=np.uint8)

    if grid:
        for gx in np.linspace(x0, x1, 9).round().astype(int):
            cv2.line(frame, (int(gx), y0), (int(gx), y1), GRID_BGR, 1)
        for gy in np.linspace(y0, y1, 9).round().astype(int):
            cv2.line(frame, (x0, int(gy)), (x1, int(gy)), GRID_BGR, 1)

    if labels:
        cv2.putText(
            frame, "1.0860", (2, y0 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.4, AXIS_TEXT_BGR, 1
        )
        cv2.putText(
            frame, "1.0840", (2, y0 + 104), cv2.FONT_HERSHEY_SIMPLEX, 0.4, AXIS_TEXT_BGR, 1
        )
        cv2.putText(
            frame, "12:45", (x0 + 60, height - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, AXIS_TEXT_BGR, 1
        )

    for candle in candles if candles is not None else default_candles(plot):
        color = candle.color
        cv2.line(frame, (candle.center, candle.high), (candle.center, candle.low), color, 1)
        left = candle.center - candle.width // 2
        right = left + candle.width - 1
        cv2.rectangle(
            frame,
            (left, candle.body_top),
            (right, candle.body_bottom),
            color,
            thickness=-1,
        )

    return frame, candles if candles is not None else default_candles(plot)
