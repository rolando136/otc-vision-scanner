"""Central configuration model for OTC Vision Scanner.

Phase 1 stores only what the capture layer needs, plus the defaults required by
later phases (score thresholds, scanning mode, expirations). All persisted
values are validated when loaded; corrupt or out-of-range values fall back to
safe defaults.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from utils.validation import clamp_int, coerce_region

APP_NAME = "OTC Vision Scanner"
APP_VERSION = "1.0.0"
APP_TAGLINE = "Pocket Option OTC \u00b7 read-only confluence scanner"

# ---------------------------------------------------------------------------
# Required defaults (Phase 1). These are not profitability assumptions.
# ---------------------------------------------------------------------------
DEFAULT_MARKET = "OTC"
DEFAULT_SCANNING_MODE = "MIXED"
SCANNING_MODES = ("MIXED", "FOCUSED")

DEFAULT_MIN_SCORE = 70  # Lowered from 85 to generate signals more easily
MIN_SCORE_BOUNDS = (70, 95)
DEFAULT_SCORE_DIFFERENCE = 20
SCORE_DIFFERENCE_BOUNDS = (5, 60)
DEFAULT_DATA_QUALITY_THRESHOLD = 75  # Lowered from 90 to work with more chart styles
DATA_QUALITY_BOUNDS = (50, 100)
DEFAULT_LATENCY_THRESHOLD_MS = 250
LATENCY_THRESHOLD_BOUNDS = (80, 2000)

EXPIRATIONS = (5, 10, 15, 30, 60)
DEFAULT_CAPTURE_FPS = 15
CAPTURE_FPS_BOUNDS = (10, 20)
DEFAULT_ASSET = "EUR/USD OTC"

# Phase 2 vision defaults. The interval is how often the background analyzer
# samples the newest frame; it is intentionally slower than capture.
DEFAULT_ANALYSIS_INTERVAL_MS = 500
ANALYSIS_INTERVAL_BOUNDS = (250, 2000)

# A searchable convenience list only. The user can type any Pocket Option OTC
# asset manually; nothing here is a claim that the asset exists on the broker.
OTC_ASSETS = (
    "EUR/USD OTC",
    "GBP/USD OTC",
    "USD/JPY OTC",
    "AUD/USD OTC",
    "USD/CAD OTC",
    "USD/CHF OTC",
    "NZD/USD OTC",
    "EUR/GBP OTC",
    "EUR/JPY OTC",
    "GBP/JPY OTC",
    "AUD/JPY OTC",
    "AUD/CAD OTC",
    "AUD/NZD OTC",
    "CAD/JPY OTC",
    "CHF/JPY OTC",
    "EUR/AUD OTC",
    "EUR/CAD OTC",
    "EUR/CHF OTC",
    "GBP/AUD OTC",
    "GBP/CAD OTC",
    "GBP/CHF OTC",
    "NZD/JPY OTC",
    "USD/SGD OTC",
    "USD/HKD OTC",
    "USD/MXN OTC",
    "USD/ZAR OTC",
    "USD/TRY OTC",
    "USD/BRL OTC",
    "USD/ARS OTC",
    "USD/EGP OTC",
    "USD/INR OTC",
    "USD/PKR OTC",
    "USD/BDT OTC",
    "USD/IDR OTC",
    "USD/COP OTC",
    "USD/NGN OTC",
    "USD/PHP OTC",
    "USD/VND OTC",
    "BTC/USD OTC",
    "ETH/USD OTC",
)

# Data-quality defaults are part of the contract but the scoring engine that
# consumes them arrives in Phase 4/6. They are persisted now so the user's
# settings survive upgrades.
DEFAULT_DATA_QUALITY_SUPPRESS = 90


@dataclass
class CaptureConfig:
    """Everything the screen-capture layer needs."""

    region: dict[str, int] | None = None
    target_fps: int = DEFAULT_CAPTURE_FPS
    window_handle: int | None = None
    window_title: str = ""
    source: str = "region"  # "region" or "window"

    def to_dict(self) -> dict[str, Any]:
        return {
            "region": dict(self.region) if self.region else None,
            "target_fps": self.target_fps,
            "window_handle": self.window_handle,
            "window_title": self.window_title,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "CaptureConfig":
        data = data if isinstance(data, Mapping) else {}
        handle = data.get("window_handle")
        try:
            handle = int(handle) if handle not in (None, "") else None
        except (TypeError, ValueError):
            handle = None
        source = str(data.get("source") or "region").lower()
        if source not in ("region", "window"):
            source = "region"
        return cls(
            region=coerce_region(data.get("region")),
            target_fps=clamp_int(
                data.get("target_fps", DEFAULT_CAPTURE_FPS),
                CAPTURE_FPS_BOUNDS[0],
                CAPTURE_FPS_BOUNDS[1],
                DEFAULT_CAPTURE_FPS,
            ),
            window_handle=handle,
            window_title=str(data.get("window_title") or "")[:300],
            source=source,
        )


@dataclass
class SignalConfig:
    """Signal-filter settings. Consumed by the analysis engine in Phase 6."""

    min_score: int = DEFAULT_MIN_SCORE
    min_score_difference: int = DEFAULT_SCORE_DIFFERENCE
    data_quality_threshold: int = DEFAULT_DATA_QUALITY_THRESHOLD
    latency_threshold_ms: int = DEFAULT_LATENCY_THRESHOLD_MS
    scanning_mode: str = DEFAULT_SCANNING_MODE
    expirations: list[int] = field(default_factory=lambda: list(EXPIRATIONS))
    asset: str = DEFAULT_ASSET
    market: str = DEFAULT_MARKET

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_score": self.min_score,
            "min_score_difference": self.min_score_difference,
            "data_quality_threshold": self.data_quality_threshold,
            "latency_threshold_ms": self.latency_threshold_ms,
            "scanning_mode": self.scanning_mode,
            "expirations": list(self.expirations),
            "asset": self.asset,
            "market": self.market,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "SignalConfig":
        data = data if isinstance(data, Mapping) else {}

        mode = str(data.get("scanning_mode") or DEFAULT_SCANNING_MODE).upper()
        if mode not in SCANNING_MODES:
            mode = DEFAULT_SCANNING_MODE

        raw_expirations = data.get("expirations", list(EXPIRATIONS))
        if not isinstance(raw_expirations, (list, tuple, set)):
            raw_expirations = list(EXPIRATIONS)
        cleaned: list[int] = []
        for value in raw_expirations:
            try:
                expiration = int(value)
            except (TypeError, ValueError):
                continue
            if expiration in EXPIRATIONS and expiration not in cleaned:
                cleaned.append(expiration)
        cleaned.sort()
        if mode == "MIXED":
            cleaned = list(EXPIRATIONS)
        elif not cleaned:
            cleaned = [10]
        elif len(cleaned) > 1:
            cleaned = [cleaned[0]]

        asset = str(data.get("asset") or DEFAULT_ASSET).strip()[:60] or DEFAULT_ASSET

        return cls(
            min_score=clamp_int(
                data.get("min_score", DEFAULT_MIN_SCORE),
                MIN_SCORE_BOUNDS[0],
                MIN_SCORE_BOUNDS[1],
                DEFAULT_MIN_SCORE,
            ),
            min_score_difference=clamp_int(
                data.get("min_score_difference", DEFAULT_SCORE_DIFFERENCE),
                SCORE_DIFFERENCE_BOUNDS[0],
                SCORE_DIFFERENCE_BOUNDS[1],
                DEFAULT_SCORE_DIFFERENCE,
            ),
            data_quality_threshold=clamp_int(
                data.get("data_quality_threshold", DEFAULT_DATA_QUALITY_THRESHOLD),
                DATA_QUALITY_BOUNDS[0],
                DATA_QUALITY_BOUNDS[1],
                DEFAULT_DATA_QUALITY_THRESHOLD,
            ),
            latency_threshold_ms=clamp_int(
                data.get("latency_threshold_ms", DEFAULT_LATENCY_THRESHOLD_MS),
                LATENCY_THRESHOLD_BOUNDS[0],
                LATENCY_THRESHOLD_BOUNDS[1],
                DEFAULT_LATENCY_THRESHOLD_MS,
            ),
            scanning_mode=mode,
            expirations=cleaned,
            asset=asset,
            market=str(data.get("market") or DEFAULT_MARKET)[:20],
        )


def _optional_price(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price <= 0 or price != price or price > 1e12:  # NaN check without math import
        return None
    return price


@dataclass
class AnalysisConfig:
    """Chart-vision, reconstruction and observation settings (Phase 2–4)."""

    enabled: bool = True
    show_overlay: bool = True
    compare_pixels: bool = False
    store_observations: bool = True
    interval_ms: int = DEFAULT_ANALYSIS_INTERVAL_MS
    price_top: float | None = None
    price_bottom: float | None = None
    top_fraction: float = 0.0
    bottom_fraction: float = 1.0
    region: dict[str, int] | None = None  # capture region the prices belong to

    @property
    def calibrated(self) -> bool:
        return (
            self.price_top is not None
            and self.price_bottom is not None
            and self.price_top > self.price_bottom > 0
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "show_overlay": self.show_overlay,
            "compare_pixels": self.compare_pixels,
            "store_observations": self.store_observations,
            "interval_ms": self.interval_ms,
            "price_top": self.price_top,
            "price_bottom": self.price_bottom,
            "top_fraction": self.top_fraction,
            "bottom_fraction": self.bottom_fraction,
            "region": dict(self.region) if self.region else None,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "AnalysisConfig":
        data = data if isinstance(data, Mapping) else {}
        top = _optional_price(data.get("price_top"))
        bottom = _optional_price(data.get("price_bottom"))
        if top is None or bottom is None or top <= bottom:
            top = bottom = None

        try:
            top_fraction = max(0.0, min(1.0, float(data.get("top_fraction", 0.0))))
        except (TypeError, ValueError):
            top_fraction = 0.0
        try:
            bottom_fraction = max(0.0, min(1.0, float(data.get("bottom_fraction", 1.0))))
        except (TypeError, ValueError):
            bottom_fraction = 1.0
        if bottom_fraction <= top_fraction:
            top_fraction, bottom_fraction = 0.0, 1.0

        return cls(
            enabled=bool(data.get("enabled", True)),
            show_overlay=bool(data.get("show_overlay", True)),
            compare_pixels=bool(data.get("compare_pixels", False)),
            store_observations=bool(data.get("store_observations", True)),
            interval_ms=clamp_int(
                data.get("interval_ms", DEFAULT_ANALYSIS_INTERVAL_MS),
                ANALYSIS_INTERVAL_BOUNDS[0],
                ANALYSIS_INTERVAL_BOUNDS[1],
                DEFAULT_ANALYSIS_INTERVAL_MS,
            ),
            price_top=top,
            price_bottom=bottom,
            top_fraction=top_fraction,
            bottom_fraction=bottom_fraction,
            region=coerce_region(data.get("region")),
        )


@dataclass
class UIConfig:
    window_width: int = 1440
    window_height: int = 900
    show_environment_notes: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_width": self.window_width,
            "window_height": self.window_height,
            "show_environment_notes": self.show_environment_notes,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "UIConfig":
        data = data if isinstance(data, Mapping) else {}
        return cls(
            window_width=clamp_int(data.get("window_width", 1440), 1180, 10000, 1440),
            window_height=clamp_int(data.get("window_height", 900), 760, 10000, 900),
            show_environment_notes=bool(data.get("show_environment_notes", True)),
        )


@dataclass
class AppConfig:
    version: int = 3
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    signals: SignalConfig = field(default_factory=SignalConfig)
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    ui: UIConfig = field(default_factory=UIConfig)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "capture": self.capture.to_dict(),
            "signals": self.signals.to_dict(),
            "analysis": self.analysis.to_dict(),
            "ui": self.ui.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "AppConfig":
        data = data if isinstance(data, Mapping) else {}
        return cls(
            version=clamp_int(data.get("version", 3), 1, 999, 3),
            capture=CaptureConfig.from_dict(data.get("capture")),
            signals=SignalConfig.from_dict(data.get("signals")),
            analysis=AnalysisConfig.from_dict(data.get("analysis")),
            ui=UIConfig.from_dict(data.get("ui")),
        )


def default_config() -> AppConfig:
    return AppConfig()
