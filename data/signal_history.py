"""Read-only signal history and snapshot-based outcome resolution (Phase 7).

A resolved result compares two estimated, calibrated chart closes. It is a
visible-snapshot price-direction proxy, not a broker settlement, market tick,
trade, or claim about profitability.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

from utils.configuration import default_signal_history_path

log = logging.getLogger(__name__)

HISTORY_SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS signal_history (
    signal_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    asset TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('CALL', 'PUT')),
    score REAL NOT NULL,
    bull_score REAL NOT NULL,
    bear_score REAL NOT NULL,
    quality_score REAL,
    expiration_seconds INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    frame_index INTEGER,
    entry_observation_id TEXT,
    entry_price REAL,
    price_basis TEXT NOT NULL,
    context_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('ACTIVE', 'EXPIRED', 'INVALIDATED', 'RESOLVED', 'UNRESOLVABLE')
    ),
    outcome TEXT CHECK (outcome IN ('WIN', 'LOSS', 'TIE')),
    exit_price REAL,
    movement REAL,
    resolved_at TEXT,
    source_observation_id TEXT,
    source_captured_at TEXT,
    resolution_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_signal_history_created
    ON signal_history(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_signal_history_pending
    ON signal_history(status, expires_at);
"""


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class SignalEvent:
    """A confirmed advisory signal recorded once at confirmation time."""

    signal_id: str
    session_id: str
    asset: str
    direction: str
    score: float
    bull_score: float
    bear_score: float
    quality_score: float | None
    expiration_seconds: int
    created_at: datetime
    expires_at: datetime
    frame_index: int | None
    entry_observation_id: str | None
    entry_price: float | None
    price_basis: str
    context_json: str
    status: str
    outcome: str | None = None
    exit_price: float | None = None
    movement: float | None = None
    resolved_at: datetime | None = None
    source_observation_id: str | None = None
    source_captured_at: datetime | None = None
    resolution_note: str = ""

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> SignalEvent:
        return cls(
            signal_id=str(row["signal_id"]),
            session_id=str(row["session_id"]),
            asset=str(row["asset"]),
            direction=str(row["direction"]),
            score=float(row["score"]),
            bull_score=float(row["bull_score"]),
            bear_score=float(row["bear_score"]),
            quality_score=(
                float(row["quality_score"])
                if row["quality_score"] is not None
                else None
            ),
            expiration_seconds=int(row["expiration_seconds"]),
            created_at=_parse_iso(str(row["created_at"])),
            expires_at=_parse_iso(str(row["expires_at"])),
            frame_index=(
                int(row["frame_index"]) if row["frame_index"] is not None else None
            ),
            entry_observation_id=(
                str(row["entry_observation_id"])
                if row["entry_observation_id"] is not None
                else None
            ),
            entry_price=(
                float(row["entry_price"]) if row["entry_price"] is not None else None
            ),
            price_basis=str(row["price_basis"]),
            context_json=str(row["context_json"]),
            status=str(row["status"]),
            outcome=str(row["outcome"]) if row["outcome"] is not None else None,
            exit_price=(
                float(row["exit_price"]) if row["exit_price"] is not None else None
            ),
            movement=(float(row["movement"]) if row["movement"] is not None else None),
            resolved_at=(
                _parse_iso(str(row["resolved_at"]))
                if row["resolved_at"] is not None
                else None
            ),
            source_observation_id=(
                str(row["source_observation_id"])
                if row["source_observation_id"] is not None
                else None
            ),
            source_captured_at=(
                _parse_iso(str(row["source_captured_at"]))
                if row["source_captured_at"] is not None
                else None
            ),
            resolution_note=str(row["resolution_note"] or ""),
        )


class SignalHistoryStore:
    """Persist confirmed advisories and resolve them from later observations."""

    def __init__(self, path: str | Path | None = None) -> None:
        default_path = default_signal_history_path()
        self.path = Path(path) if path is not None else default_path
        self._conn: sqlite3.Connection | None = None
        self._error = ""

    @property
    def available(self) -> bool:
        return self._conn is not None

    @property
    def last_error(self) -> str:
        return self._error

    def initialize(self) -> bool:
        if self._conn is not None:
            return True
        conn: sqlite3.Connection | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > HISTORY_SCHEMA_VERSION:
                raise RuntimeError(
                    f"signal history schema {version} is newer than supported "
                    f"{HISTORY_SCHEMA_VERSION}"
                )
            conn.executescript(_SCHEMA)
            conn.execute(f"PRAGMA user_version={HISTORY_SCHEMA_VERSION}")
            conn.commit()
            self._conn = conn
            self._error = ""
            return True
        except (sqlite3.Error, OSError, RuntimeError) as exc:
            self._error = str(exc)
            log.warning("Signal history unavailable at %s: %s", self.path, exc)
            if conn is not None:
                conn.close()
            return False

    def _connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("signal history store is not initialized")
        return self._conn

    def save(self, event: SignalEvent) -> bool:
        if event.direction not in ("CALL", "PUT"): 
            raise ValueError("only confirmed CALL/PUT assessments can be recorded")
        if event.expiration_seconds <= 0:
            raise ValueError("signal expiration must be positive")
        if event.status != "ACTIVE":
            raise ValueError("new signal records must start ACTIVE")
        if event.entry_price is not None and (
            not math.isfinite(event.entry_price) or event.entry_price <= 0
        ):
            raise ValueError("entry price must be a finite positive estimate")
        if event.quality_score is not None and not math.isfinite(event.quality_score):
            raise ValueError("quality score must be finite when available")
        if event.expires_at < event.created_at:
            raise ValueError("signal expiry cannot precede its confirmation time")
        try:
            context = json.loads(event.context_json)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ValueError("signal context must be valid JSON") from exc
        if not isinstance(context, dict) or context.get("asset") != event.asset:
            raise ValueError("signal context asset must match the event asset")
        if not all(
            math.isfinite(value)
            for value in (event.score, event.bull_score, event.bear_score)
        ):
            raise ValueError("signal checklist scores must be finite")
        conn = self._connection()
        try:
            cursor = conn.execute(
                """INSERT OR IGNORE INTO signal_history (
                    signal_id, session_id, asset, direction, score, bull_score,
                    bear_score, quality_score, expiration_seconds, created_at,
                    expires_at, frame_index, entry_observation_id, entry_price,
                    price_basis, context_json, status, resolution_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", 
                (
                    event.signal_id,
                    event.session_id,
                    event.asset,
                    event.direction,
                    float(event.score),
                    float(event.bull_score),
                    float(event.bear_score),
                    event.quality_score,
                    int(event.expiration_seconds),
                    _utc_iso(event.created_at),
                    _utc_iso(event.expires_at),
                    event.frame_index,
                    event.entry_observation_id,
                    event.entry_price,
                    event.price_basis,
                    event.context_json,
                    event.status,
                    event.resolution_note,
                ),
            )
            conn.commit()
            self._error = ""
            return cursor.rowcount == 1
        except sqlite3.Error as exc:
            conn.rollback()
            self._error = str(exc)
            log.warning("Could not save signal history: %s", exc)
            return False

    def transition(
        self,
        signal_id: str,
        *,
        status: str,
        resolution_note: str = "",
    ) -> bool:
        """Record an advisory lifecycle transition without changing its data."""
        if status not in ("EXPIRED", "INVALIDATED", "UNRESOLVABLE"):
            raise ValueError("invalid terminal lifecycle status")
        conn = self._connection()
        try:
            cursor = conn.execute(
                """UPDATE signal_history SET status = ?, resolution_note = ?
                   WHERE signal_id = ? AND status = 'ACTIVE'""",
                (status, resolution_note, signal_id),
            )
            conn.commit()
            self._error = ""
            return cursor.rowcount == 1
        except sqlite3.Error as exc:
            conn.rollback()
            self._error = str(exc)
            log.warning("Could not transition signal history state: %s", exc)
            return False

    def resolve_due(
        self,
        *, 
        captured_at: datetime,
        asset: str,
        context_json: str,
        exit_price: float | None,
        observation_id: str,
        usable: bool,
        calibrated: bool,
    ) -> int:
        """Resolve eligible signals using a saved later chart observation.

        Only rows whose expiry has passed, asset and capture/calibration context
        match exactly, and entry/exit estimates are available can be resolved.
        A mismatch is left pending rather than guessed or force-matched.
        """
        if not usable or not calibrated or exit_price is None or not observation_id:
            return 0
        if not math.isfinite(exit_price) or exit_price <= 0:
            return 0
        try:
            context = json.loads(context_json)
        except (json.JSONDecodeError, TypeError):
            return 0
        if not isinstance(context, dict) or context.get("asset") != asset:
            return 0
        conn = self._connection()
        observed_at = captured_at.astimezone(UTC) if captured_at.tzinfo else captured_at.replace(tzinfo=UTC)
        resolved = 0
        try:
            rows = conn.execute(
                "SELECT * FROM signal_history WHERE status = 'EXPIRED'"
            ).fetchall()
            for row in rows:
                event = SignalEvent.from_row(row)
                if event.asset != asset or event.context_json != context_json:
                    continue
                if event.entry_price is None or observed_at <= event.expires_at:
                    continue
                if observation_id == event.entry_observation_id:
                    continue
                movement = float(exit_price - event.entry_price)
                if movement == 0.0:
                    outcome = "TIE"
                elif (event.direction == "CALL" and movement > 0.0) or (
                    event.direction == "PUT" and movement < 0.0
                ):
                    outcome = "WIN"
                else:
                    outcome = "LOSS"
                cursor = conn.execute(
                    """UPDATE signal_history SET status = 'RESOLVED', outcome = ?,
                       exit_price = ?, movement = ?, resolved_at = ?,
                       source_observation_id = ?, source_captured_at = ?,
                       resolution_note = ?
                       WHERE signal_id = ? AND status = 'EXPIRED'""", 
                    (
                        outcome,
                        float(exit_price),
                        movement,
                        _utc_iso(observed_at),
                        observation_id,
                        _utc_iso(observed_at),
                        "Estimated calibrated close comparison from a later saved observation; not broker settlement.",
                        event.signal_id,
                    ),
                )
                resolved += cursor.rowcount
            conn.commit()
            self._error = ""
            return resolved
        except (sqlite3.Error, ValueError) as exc:
            conn.rollback()
            self._error = str(exc)
            log.warning("Could not resolve signal outcomes: %s", exc)
            return 0

    def recent(self, limit: int = 12) -> tuple[SignalEvent, ...]:
        if self._conn is None and not self.initialize():
            return ()
        assert self._conn is not None
        try:
            rows = self._conn.execute(
                "SELECT * FROM signal_history ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (max(1, min(500, int(limit))),),
            ).fetchall()
            self._error = ""
            return tuple(SignalEvent.from_row(row) for row in rows)
        except sqlite3.Error as exc:
            self._error = str(exc)
            log.warning("Could not read signal history: %s", exc)
            return ()

    def all_events(self) -> tuple[SignalEvent, ...]:
        if self._conn is None and not self.initialize():
            return ()
        assert self._conn is not None
        try:
            rows = self._conn.execute(
                "SELECT * FROM signal_history ORDER BY created_at, signal_id"
            ).fetchall()
            self._error = ""
            return tuple(SignalEvent.from_row(row) for row in rows)
        except sqlite3.Error as exc:
            self._error = str(exc)
            log.warning("Could not read all signal history: %s", exc)
            return ()

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except sqlite3.Error as exc:
                log.warning("Could not close signal history: %s", exc)
            self._conn = None

    def __enter__(self) -> Self:
        if not self.initialize():
            raise OSError(self.last_error)
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def context_fingerprint(
    *, asset: str, capture_region: dict[str, int] | None, calibration: dict[str, Any]
) -> str:
    """Canonical equality key: asset, screen region, and user price anchors."""
    return json.dumps(
        {
            "asset": " ".join(asset.split()),
            "capture_region": capture_region,
            "calibration": calibration,
        },
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
