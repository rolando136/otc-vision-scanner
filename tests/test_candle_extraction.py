"""Candle extraction tests with known synthetic geometry."""

from __future__ import annotations

import numpy as np

from analysis.candle_extraction import extract_candles
from analysis.chart_detection import ChartBounds
from tests.synthetic import SynthCandle, make_chart

BOUNDS = ChartBounds(x=40, y=20, w=560, h=320, method="test", confidence=0.9)


def test_extracts_known_candles() -> None:
    frame, expected = make_chart()
    series = extract_candles(frame, BOUNDS)
    assert series.count == len(expected)
    assert abs(series.pitch - 70.0) <= 2.0
    assert series.regularity >= 0.9
    assert series.purity >= 0.95
    assert series.splits == 0
    assert series.quality >= 70.0

    for actual, want in zip(series.candles, expected):
        assert abs(actual.high_y - want.high) <= 1
        assert abs(actual.low_y - want.low) <= 1
        assert abs(actual.body_top - want.body_top) <= 1
        assert abs(actual.body_bottom - want.body_bottom) <= 1
        assert actual.direction == want.direction
        if want.direction == "bull":
            assert actual.open_y == actual.body_bottom
            assert actual.close_y == actual.body_top
        else:
            assert actual.open_y == actual.body_top
            assert actual.close_y == actual.body_bottom


def test_doji_body_collapses_to_one_row() -> None:
    doji = SynthCandle(
        center=100,
        width=8,
        high=60,
        low=120,
        body_top=90,
        body_bottom=90,
        direction="bull",
    )
    frame, _ = make_chart(candles=[doji], labels=False)
    series = extract_candles(frame, BOUNDS)
    assert series.count == 1
    candle = series.candles[0]
    assert candle.body_height == 1
    assert candle.high_y == 60
    assert candle.low_y == 120


def test_touching_candles_are_split_and_flagged() -> None:
    plot = (40, 20, 560, 320)
    candles: list[SynthCandle] = []
    for index in range(4):
        center = 70 + index * 20
        body_top = 100 + index * 10
        candles.append(
            SynthCandle(
                center=center,
                width=9,
                high=body_top - 10,
                low=body_top + 35,
                body_top=body_top,
                body_bottom=body_top + 24,
                direction="bull" if index % 2 == 0 else "bear",
            )
        )
    for center in (150, 170):
        candles.append(
            SynthCandle(
                center=center,
                width=20,
                high=90,
                low=160,
                body_top=110,
                body_bottom=150,
                direction="bull",
            )
        )
    frame, _ = make_chart(plot=plot, candles=candles, labels=False)
    series = extract_candles(frame, BOUNDS)
    assert series.count == 6
    assert series.splits == 2
    assert series.quality < 100.0


def test_blank_plot_reports_no_colors() -> None:
    frame = np.full((400, 640, 3), 25, dtype=np.uint8)
    series = extract_candles(frame, BOUNDS)
    assert series.count == 0
    assert series.quality == 0.0
    assert any("no bull/bear" in issue for issue in series.issues)


def test_tiny_bounds_is_rejected() -> None:
    frame, _ = make_chart()
    series = extract_candles(frame, ChartBounds(0, 0, 2, 2, "test", 0.1))
    assert series.count == 0
    assert series.issues
