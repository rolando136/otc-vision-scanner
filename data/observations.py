"""Local SQLite persistence for timestamped observations.

The database is append-only from the app's point of view. It stores exactly
what the vision pipeline measured, together with the quality verdict and the
calibration state; it does not store or imply market ticks, signals or trades.

Failures are reported, never fatal: a locked or unwritable database disables
persistence for the session while capture and analysis keep running.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from analysis.observations import Observation
from utils.configuration import default_observation_path

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    frame_index INTEGER NOT NULL,
    monotonic_ts REAL NOT NULL,
    region_json TEXT,
    frame_width INTEGER NOT NULL,
    frame_height INTEGER NOT NULL,
    candle_count INTEGER NOT NULL,
    continuity TEXT NOT NULL,
    count_delta INTEGER NOT NULL,
    quality_score REAL NOT NULL,
    quality_level TEXT NOT NULL,
    usable INTEGER NOT NULL,
    detection_method TEXT,
    detection_confidence REAL NOT NULL,
    reconstruction_fit REAL,
    calibrated INTEGER NOT NULL,
    calibration_json TEXT,
    analysis_ms REAL NOT NULL,
    candles_json TEXT NOT NULL,
    issues_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_observations_session
    ON observations(session_id, captured_at);
CREATE INDEX IF NOT EXISTS idx_observations_captured
    ON observations(captured_at);
"""


class ObservationStore:
    """Connection wrapper with explicit availability and error reporting."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_observation_path()
        self._conn: sqlite3.Connection | None = None
        self._error: str = ""

    @property
    def available(self) -> bool:
        return self._conn is not None

    @property
    def last_error(self) -> str:
        return self._error

    def initialize(self) -> bool:
        if self._conn is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"observation database schema {version} is newer than "
                    f"supported {SCHEMA_VERSION}"
                )
            if version < SCHEMA_VERSION:
                conn.executescript(_SCHEMA)
                conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            conn.commit()
            self._conn = conn
            self._error = ""
            return True
        except (sqlite3.Error, OSError, RuntimeError) as exc:
            self._error = str(exc)
            log.warning("Observation storage unavailable at %s: %s", self.path, exc)
            try:
                conn.close()  # type: ignore[possibly-undefined]
            except Exception:
                pass
            self._conn = None
            return False

    def _serialize(self, observation: Observation) -> dict[str, Any]:
        record = observation.to_record()
        return {
            "observation_id": record["observation_id"],
            "session_id": record["session_id"],
            "captured_at": record["captured_at"],
            "frame_index": record["frame_index"],
            "monotonic_ts": record["monotonic_ts"],
            "region_json": (
                json.dumps(record["region"], separators=(",", ":"))
                if record["region"] is not None
                else None
            ),
            "frame_width": record["frame_width"],
            "frame_height": record["frame_height"],
            "candle_count": record["candle_count"],
            "continuity": record["continuity"],
            "count_delta": record["count_delta"],
            "quality_score": record["quality_score"],
            "quality_level": record["quality_level"],
            "usable": 1 if record["usable"] else 0,
            "detection_method": record["detection_method"],
            "detection_confidence": record["detection_confidence"],
            "reconstruction_fit": record["reconstruction_fit"],
            "calibrated": 1 if record["calibrated"] else 0,
            "calibration_json": (
                json.dumps(record["calibration"], separators=(",", ":"))
                if record["calibration"] is not None
                else None
            ),
            "analysis_ms": record["analysis_ms"],
            "candles_json": json.dumps(record["candles"], separators=(",", ":")),
            "issues_json": json.dumps(record["issues"], separators=(",", ":")),
        }

    def save(self, observation: Observation) -> bool:
        """Insert one observation. Returns ``False`` for duplicates/failures."""
        if self._conn is None and not self.initialize():
            return False
        assert self._conn is not None
        values = self._serialize(observation)
        try:
            cursor = self._conn.execute(
                """
                INSERT OR IGNORE INTO observations (
                    observation_id, session_id, captured_at, frame_index,
                    monotonic_ts, region_json, frame_width, frame_height,
                    candle_count, continuity, count_delta, quality_score,
                    quality_level, usable, detection_method,
                    detection_confidence, reconstruction_fit, calibrated,
                    calibration_json, analysis_ms, candles_json, issues_json
                ) VALUES (
                    :observation_id, :session_id, :captured_at, :frame_index,
                    :monotonic_ts, :region_json, :frame_width, :frame_height,
                    :candle_count, :continuity, :count_delta, :quality_score,
                    :quality_level, :usable, :detection_method,
                    :detection_confidence, :reconstruction_fit, :calibrated,
                    :calibration_json, :analysis_ms, :candles_json, :issues_json
                )
                """,
                values,
            )
            self._conn.commit()
            self._error = ""
            return cursor.rowcount == 1
        except sqlite3.Error as exc:
            self._error = str(exc)
            log.warning("Could not store observation %s: %s", observation.observation_id, exc)
            return False

    def count(self, session_id: str | None = None) -> int:
        if self._conn is None and not self.initialize():
            return 0
        assert self._conn is not None
        try:
            if session_id is None:
                row = self._conn.execute(
                    "SELECT COUNT(*) FROM observations"
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT COUNT(*) FROM observations WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
            return int(row[0]) if row is not None else 0
        except sqlite3.Error as exc:
            self._error = str(exc)
            log.warning("Could not count observations: %s", exc)
            return 0

    def recent(
        self, limit: int = 20, session_id: str | None = None
    ) -> list[dict[str, Any]]:
        if self._conn is None and not self.initialize():
            return []
        assert self._conn is not None
        limit = max(1, min(500, int(limit)))
        try:
            if session_id is None:
                rows = self._conn.execute(
                    "SELECT * FROM observations ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM observations WHERE session_id = ? "
                    "ORDER BY id DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
        except sqlite3.Error as exc:
            self._error = str(exc)
            log.warning("Could not read observations: %s", exc)
            return []

        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(self._deserialize_row(row))
        return result

    @staticmethod
    def _deserialize_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for key, column in (
            ("region", "region_json"),
            ("calibration", "calibration_json"),
            ("candles", "candles_json"),
            ("issues", "issues_json"),
        ):
            raw = item.pop(column, None)
            try:
                item[key] = json.loads(raw) if raw else None
            except (TypeError, ValueError):
                item[key] = None
        item["usable"] = bool(item.get("usable"))
        item["calibrated"] = bool(item.get("calibrated"))
        return item

    def chronological(
        self,
        session_id: str | None = None,
        limit: int | None = None,
    ) -> tuple[Observation, ...]:
        """Return stored observations in chronological capture order."""
        if self._conn is None and not self.initialize():
            return ()
        assert self._conn is not None
        query = "SELECT * FROM observations"
        params: list[Any] = []
        if session_id is not None:
            query += " WHERE session_id = ?"
            params.append(session_id)
        query += " ORDER BY captured_at ASC, id ASC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(max(1, int(limit)))
        try:
            rows = self._conn.execute(query, params).fetchall()
        except sqlite3.Error as exc:
            self._error = str(exc)
            log.warning("Could not read chronological observations: %s", exc)
            return ()
        observations: list[Observation] = []
        for row in rows:
            try:
                observations.append(Observation.from_record(self._deserialize_row(row)))
            except (KeyError, TypeError, ValueError) as exc:
                log.warning("Skipping malformed observation row: %s", exc)
        return tuple(observations)

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.commit()
            except sqlite3.Error:
                pass
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
            self._conn = None
