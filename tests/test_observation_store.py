"""SQLite observation store tests: schema, round-trip and non-fatal failures."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from data.observations import SCHEMA_VERSION, ObservationStore
from tests.observation_helpers import make_observation


def test_initialize_creates_schema_and_version(tmp_path) -> None:
    path = tmp_path / "nested" / "observations.sqlite3"
    store = ObservationStore(path)

    assert store.initialize()
    assert store.available
    assert store.last_error == ""
    assert path.exists()

    with sqlite3.connect(path) as conn:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    assert version == SCHEMA_VERSION
    assert "observations" in tables
    store.close()


def test_save_count_and_session_filter(tmp_path) -> None:
    store = ObservationStore(tmp_path / "observations.sqlite3")
    first = make_observation(session_id="alpha", frame_index=1)
    second = make_observation(session_id="beta", frame_index=1)

    assert store.save(first)
    assert store.save(second)
    assert store.count() == 2
    assert store.count("alpha") == 1
    assert store.count("beta") == 1
    assert store.count("missing") == 0
    store.close()


def test_duplicate_observation_id_is_ignored(tmp_path) -> None:
    store = ObservationStore(tmp_path / "observations.sqlite3")
    observation = make_observation(frame_index=4)

    assert store.save(observation)
    assert not store.save(observation)
    assert store.count() == 1
    assert store.last_error == ""
    store.close()


def test_recent_parses_json_columns(tmp_path) -> None:
    store = ObservationStore(tmp_path / "observations.sqlite3")
    observation = make_observation(frame_index=9)
    assert store.save(observation)

    rows = store.recent(limit=5)
    assert len(rows) == 1
    row = rows[0]
    assert row["observation_id"] == observation.observation_id
    assert row["candle_count"] == observation.candle_count
    assert isinstance(row["candles"], list)
    assert len(row["candles"]) == observation.candle_count
    assert isinstance(row["calibration"], dict)
    assert row["region"] == {"x": 0, "y": 0, "w": 640, "h": 400}
    assert row["usable"] is True
    assert row["calibrated"] is True
    assert row["continuity"] == "new"
    store.close()


def test_bad_path_disables_storage_without_raising(tmp_path) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("blocked", encoding="utf-8")
    store = ObservationStore(blocker / "observations.sqlite3")

    assert not store.initialize()
    assert not store.available
    assert store.last_error
    assert not store.save(make_observation())
    assert store.count() == 0
    assert store.recent() == []
    store.close()


def test_newer_schema_is_rejected(tmp_path) -> None:
    path = tmp_path / "observations.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION + 5}")

    store = ObservationStore(path)
    assert not store.initialize()
    assert not store.available
    assert "newer" in store.last_error
    store.close()


def test_close_releases_connection_and_reopen_works(tmp_path) -> None:
    path = tmp_path / "observations.sqlite3"
    store = ObservationStore(path)
    assert store.save(make_observation())
    store.close()
    assert not store.available

    reopened = ObservationStore(path)
    assert reopened.count() == 1
    reopened.close()


def test_chronological_returns_ordered_observations_and_filters(tmp_path) -> None:
    store = ObservationStore(tmp_path / "observations.sqlite3")
    base = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    later = make_observation(session_id="alpha", frame_index=2, captured_at=base + timedelta(seconds=10))
    earlier = make_observation(session_id="alpha", frame_index=1, captured_at=base)
    other = make_observation(session_id="beta", frame_index=1, captured_at=base + timedelta(seconds=5))

    assert store.save(later)
    assert store.save(other)
    assert store.save(earlier)

    ordered = store.chronological()
    assert [item.observation_id for item in ordered] == [
        earlier.observation_id,
        other.observation_id,
        later.observation_id,
    ]
    alpha_only = store.chronological(session_id="alpha", limit=1)
    assert [item.observation_id for item in alpha_only] == [earlier.observation_id]
    store.close()
