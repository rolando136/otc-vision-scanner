"""Persistent JSON configuration with atomic writes and safe fallbacks."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from config import AppConfig, default_config

log = logging.getLogger(__name__)


def app_data_dir() -> Path:
    """Return the per-user local application data directory."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "OTCVisionScanner"
        return Path.home() / "AppData" / "Local" / "OTCVisionScanner"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "OTCVisionScanner"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "otc-vision-scanner"


def default_config_path() -> Path:
    return app_data_dir() / "config.json"


def default_observation_path() -> Path:
    """SQLite database for timestamped observations (Phase 4)."""
    return app_data_dir() / "observations.sqlite3"


def default_signal_history_path() -> Path:
    """SQLite database for confirmed signal history and proxy outcomes (Phase 7)."""
    return app_data_dir() / "signal_history.sqlite3"


class ConfigStore:
    """Load/save :class:`AppConfig` as validated JSON."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_config_path()

    def load(self) -> AppConfig:
        if not self.path.exists():
            return default_config()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            log.warning("Could not read configuration %s: %s. Using defaults.", self.path, exc)
            return default_config()
        if not isinstance(raw, dict):
            log.warning("Configuration %s is not a JSON object. Using defaults.", self.path)
            return default_config()
        try:
            return AppConfig.from_dict(raw)
        except Exception:  # defensive: never let bad settings block startup
            log.exception("Configuration validation failed. Using defaults.")
            return default_config()

    def save(self, config: AppConfig) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        try:
            tmp.write_text(payload + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            log.error("Could not save configuration to %s: %s", self.path, exc)
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        log.debug("Configuration saved to %s", self.path)
        return self.path

    def reset(self) -> AppConfig:
        config = default_config()
        self.save(config)
        return config

    def exists(self) -> bool:
        return self.path.exists()


def load_config(path: str | Path | None = None) -> AppConfig:
    return ConfigStore(path).load()


def save_config(config: AppConfig, path: str | Path | None = None) -> Path:
    return ConfigStore(path).save(config)


def config_preview(config: AppConfig) -> dict[str, Any]:
    """Small dict useful for diagnostics/logging."""
    return {
        "path": str(ConfigStore().path),
        "fps": config.capture.target_fps,
        "region": config.capture.region,
        "asset": config.signals.asset,
        "mode": config.signals.scanning_mode,
        "expirations": config.signals.expirations,
        "min_score": config.signals.min_score,
    }
