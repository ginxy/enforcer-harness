"""Engine-owned SQLite access. Import this only from a feature's store.py."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.generated import model

_PATH: Path | None = None
FEATURES_DIR = Path(__file__).resolve().parents[1] / "features"


def configure(path: str | Path) -> None:
    global _PATH
    _PATH = Path(path)


def _row(cursor: sqlite3.Cursor, values: tuple) -> dict:
    return {column[0]: value for column, value in zip(cursor.description, values, strict=True)}


def connect() -> sqlite3.Connection:
    if _PATH is None:
        raise RuntimeError("database is not configured")
    connection = sqlite3.connect(_PATH, timeout=10, isolation_level=None)
    connection.row_factory = _row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def query(sql: str, params: tuple | list = ()) -> list[dict]:
    connection = connect()
    try:
        return connection.execute(sql, params).fetchall()
    finally:
        connection.close()


def one(sql: str, params: tuple | list = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple | list = ()) -> int:
    """Run one write statement; returns the number of affected rows."""
    connection = connect()
    try:
        return connection.execute(sql, params).rowcount
    finally:
        connection.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Atomic multi-statement write: `with db.transaction() as tx: tx.execute(...)`."""
    connection = connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def new_id() -> str:
    return uuid.uuid4().hex


def migrate() -> None:
    """Apply app/features/<slug>/schema.sql once per active feature, in map order."""
    connection = connect()
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS _migrations (feature TEXT PRIMARY KEY)")
        done = {row["feature"] for row in connection.execute("SELECT feature FROM _migrations")}
        for feature in model.FEATURES:
            if feature in done:
                continue
            schema = FEATURES_DIR / feature.replace("-", "_") / "schema.sql"
            script = schema.read_text() if schema.is_file() else ""
            record = f"\nINSERT INTO _migrations VALUES ('{feature}');\nCOMMIT;"
            connection.executescript("BEGIN;\n" + script + record)
    finally:
        connection.close()
