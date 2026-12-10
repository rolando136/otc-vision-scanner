"""Logging setup (console + rotating file) shared by CLI and GUI."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from utils.configuration import app_data_dir

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def log_file_path() -> Path:
    return app_data_dir() / "logs" / "otc_vision_scanner.log"


def configure_logging(level: int = logging.INFO, *, verbose: bool = False) -> Path:
    """Configure root logging once. Returns the log file path."""
    path = log_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else level)

    for handler in list(root.handlers):
        if getattr(handler, "_otc_handler", False):
            root.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(LOG_FORMAT)

    file_handler = RotatingFileHandler(
        path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.DEBUG)
    file_handler._otc_handler = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console._otc_handler = True  # type: ignore[attr-defined]
    root.addHandler(console)

    logging.captureWarnings(True)
    logging.getLogger(__name__).debug("Logging initialised at %s", path)
    return path
