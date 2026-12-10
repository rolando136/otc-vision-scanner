"""Timestamped observation model, duplicate suppression and continuity tests."""

from __future__ import annotations

import json
from dataclasses import replace

from analysis.observations import Observation, ObservationTracker, observation_signature
from tests.observation_helpers import (
    calibrated_analysis,
    make_observation,
    uncalibrated_analysis,
)


def test_calibrated_observation_carries_estimated_prices_and_metadata() -> None:
    analysis, report = calibrated_analysis()
    observation = make_observation(analysis, report, frame_index=7)

    assert observation.candle_count == 8
    assert observation.usable
    assert observation.quality_level == "good"
    assert observation.calibrated
    assert observation.prices_available
    assert observation.reconstruction_fit == report.score
    assert observation.detection_confidence > 0.3
    assert observation.region == {"x": 0, "y": 0, "w": 640, "h": 400}
    assert observation.frame_size == (640, 400)
    assert observation.candles[0].open is not None
    assert observation.candles[0].open > observation.candles[0].low


def test_uncalibrated_observation_has_pixels_only() -> None:
    analysis, report = uncalibrated_analysis()
    observation = make_observation(analysis, report)

    assert not observation.calibrated
    assert not observation.prices_available
    assert observation.calibration is None
    assert all(
        candle.open is None and candle.close is None for candle in observation.candles
    )


def test_record_is_json_serializable() -> None:
    analysis, report = calibrated_analysis()
    record = make_observation(analysis, report).to_record()

    payload = json.dumps(record)
    restored = json.loads(payload)
    assert restored["observation_id"] == record["observation_id"]
    assert len(restored["candles"]) == 8
    assert restored["calibration"]["source"] == "manual-axis"
    assert restored["usable"] is True


def test_tracker_suppresses_duplicate_geometry() -> None:
    analysis, report = calibrated_analysis()
    first = make_observation(analysis, report, frame_index=1)
    duplicate = replace(
        first,
        observation_id="another-id",
        frame_index=2,
    )

    tracker = ObservationTracker()
    annotated, is_duplicate = tracker.observe(first)
    assert not is_duplicate
    assert annotated.continuity == "new"
    assert annotated.count_delta == 0
    assert observation_signature(annotated) == observation_signature(first)

    same, is_duplicate = tracker.observe(duplicate)
    assert is_duplicate
    assert same.continuity == "same"
    assert same.count_delta == 0
    assert tracker.previous is annotated


def test_tracker_classifies_continuing_and_jump() -> None:
    analysis, report = calibrated_analysis()
    first = make_observation(analysis, report)

    tracker = ObservationTracker()
    tracker.observe(first)

    changed_direction = list(first.candles)
    changed_direction[0] = replace(changed_direction[0], direction="bear")
    continuing = replace(
        first, candles=tuple(changed_direction), observation_id="continuing"
    )
    annotated, is_duplicate = tracker.observe(continuing)
    assert not is_duplicate
    assert annotated.continuity == "continuing"
    assert annotated.count_delta == 0

    trimmed = replace(first, candles=first.candles[:-1], observation_id="trimmed")
    trimmed_annotated, is_duplicate = tracker.observe(trimmed)
    assert not is_duplicate
    assert trimmed_annotated.continuity == "continuing"
    assert trimmed_annotated.count_delta == -1

    shifted_candles = tuple(
        replace(
            candle,
            high_y=candle.high_y + 220,
            low_y=candle.low_y + 220,
            open_y=candle.open_y + 220,
            close_y=candle.close_y + 220,
        )
        for candle in first.candles[:4]
    )
    jump = replace(first, candles=shifted_candles, observation_id="jump")
    jump_annotated, is_duplicate = tracker.observe(jump)
    assert not is_duplicate
    assert jump_annotated.continuity == "jump"
    assert jump_annotated.count_delta == -3

    tracker.reset()
    assert tracker.previous is None


def test_observation_from_record_roundtrips_calibrated_and_uncalibrated() -> None:
    cal_analysis, cal_report = calibrated_analysis()
    calibrated = make_observation(cal_analysis, cal_report, frame_index=3)
    assert Observation.from_record(calibrated.to_record()) == calibrated

    uncal_analysis, uncal_report = uncalibrated_analysis()
    uncalibrated = make_observation(uncal_analysis, uncal_report, frame_index=4)
    assert Observation.from_record(uncalibrated.to_record()) == uncalibrated
