"""Configuration persistence and validation tests."""

from __future__ import annotations

import json

from config import (
    DEFAULT_CAPTURE_FPS,
    DEFAULT_MIN_SCORE,
    EXPIRATIONS,
    AppConfig,
    CaptureConfig,
    SignalConfig,
)
from utils.configuration import ConfigStore, default_config_path


def test_defaults_match_product_contract(tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()

    assert config.signals.min_score == 70
    assert config.signals.min_score == DEFAULT_MIN_SCORE
    assert config.signals.scanning_mode == "MIXED"
    assert config.signals.expirations == list(EXPIRATIONS)
    assert config.signals.data_quality_threshold == 75
    assert config.signals.asset == "EUR/USD OTC"
    assert config.capture.target_fps == DEFAULT_CAPTURE_FPS
    assert config.capture.region is None
    assert not store.path.exists()


def test_round_trip_keeps_values(tmp_path) -> None:
    store = ConfigStore(tmp_path / "nested" / "config.json")
    config = AppConfig(
        capture=CaptureConfig(
            region={"x": 100, "y": 200, "w": 800, "h": 500},
            target_fps=20,
            window_handle=4242,
            window_title="Pocket Option - Brave",
            source="window",
        ),
        signals=SignalConfig(
            min_score=91,
            min_score_difference=25,
            data_quality_threshold=96,
            latency_threshold_ms=180,
            scanning_mode="FOCUSED",
            expirations=[30],
            asset="GBP/JPY OTC",
        ),
    )
    store.save(config)
    loaded = store.load()

    assert loaded.capture.region == {"x": 100, "y": 200, "w": 800, "h": 500}
    assert loaded.capture.target_fps == 20
    assert loaded.capture.window_handle == 4242
    assert loaded.capture.source == "window"
    assert loaded.signals.min_score == 91
    assert loaded.signals.scanning_mode == "FOCUSED"
    assert loaded.signals.expirations == [30]
    assert loaded.signals.asset == "GBP/JPY OTC"


def test_out_of_range_and_invalid_values_are_repaired(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "capture": {
                    "target_fps": 99,
                    "region": {"x": 0, "y": 0, "w": 4, "h": 200},
                    "window_handle": "not-a-handle",
                },
                "signals": {
                    "min_score": 200,
                    "min_score_difference": -12,
                    "data_quality_threshold": 3,
                    "latency_threshold_ms": 99999,
                    "scanning_mode": "TURBO",
                    "expirations": [5, 5, 7, "10", 30],
                    "asset": "   ",
                },
            }
        ),
        encoding="utf-8",
    )
    config = ConfigStore(path).load()

    assert config.capture.target_fps == 20  # clamped to supported max
    assert config.capture.region is None  # too small, rejected not resized
    assert config.capture.window_handle is None
    assert config.signals.min_score == 95
    assert config.signals.min_score_difference == 5
    assert config.signals.data_quality_threshold == 50
    assert config.signals.latency_threshold_ms == 2000
    assert config.signals.scanning_mode == "MIXED"
    assert config.signals.expirations == list(EXPIRATIONS)
    assert config.signals.asset == "EUR/USD OTC"


def test_mixed_mode_forces_all_expirations() -> None:
    signals = SignalConfig.from_dict(
        {"scanning_mode": "MIXED", "expirations": [5], "min_score": 85}
    )
    assert signals.expirations == list(EXPIRATIONS)


def test_focused_mode_requires_single_expiration() -> None:
    signals = SignalConfig.from_dict(
        {"scanning_mode": "FOCUSED", "expirations": [15, 60]}
    )
    assert signals.expirations == [15]
    empty = SignalConfig.from_dict({"scanning_mode": "FOCUSED", "expirations": []})
    assert empty.expirations == [10]


def test_corrupt_json_falls_back_to_defaults(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{ this is not valid json", encoding="utf-8")
    config = ConfigStore(path).load()
    assert config.signals.min_score == 70


def test_non_object_json_falls_back_to_defaults(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    config = ConfigStore(path).load()
    assert config.signals.min_score == 70


def test_save_is_atomic_and_leaves_no_temp_file(tmp_path) -> None:
    store = ConfigStore(tmp_path / "config.json")
    store.save(AppConfig())
    assert store.path.exists()
    assert not (tmp_path / "config.json.tmp").exists()
    payload = json.loads(store.path.read_text(encoding="utf-8"))
    assert payload["signals"]["min_score"] == 70


def test_default_config_path_is_local(tmp_path, monkeypatch) -> None:
    path = default_config_path()
    assert path.name == "config.json"
    assert "OTCVisionScanner" in str(path) or "otc-vision-scanner" in str(path)


def test_analysis_config_round_trip_and_repairs() -> None:
    from config import AnalysisConfig

    config = AnalysisConfig(
        enabled=False,
        show_overlay=False,
        compare_pixels=True,
        interval_ms=750,
        price_top=1.0862,
        price_bottom=1.0842,
        top_fraction=0.1,
        bottom_fraction=0.9,
        region={"x": 10, "y": 20, "w": 800, "h": 500},
    )
    restored = AnalysisConfig.from_dict(config.to_dict())
    assert restored.enabled is False
    assert restored.show_overlay is False
    assert restored.compare_pixels is True
    assert restored.interval_ms == 750
    assert restored.price_top == 1.0862
    assert restored.region == {"x": 10, "y": 20, "w": 800, "h": 500}
    assert restored.calibrated

    repaired = AnalysisConfig.from_dict(
        {
            "price_top": "bad",
            "price_bottom": 1.0,
            "top_fraction": 5,
            "bottom_fraction": 0.2,
            "interval_ms": 99999,
            "region": {"x": 0, "y": 0, "w": 2, "h": 2},
        }
    )
    assert repaired.price_top is None
    assert repaired.price_bottom is None
    assert repaired.top_fraction == 0.0
    assert repaired.bottom_fraction == 1.0
    assert repaired.interval_ms == 2000
    assert repaired.region is None


def test_inverted_analysis_prices_are_dropped() -> None:
    from config import AnalysisConfig

    inverted = AnalysisConfig.from_dict({"price_top": 1.0, "price_bottom": 2.0})
    assert inverted.price_top is None
    assert not inverted.calibrated
