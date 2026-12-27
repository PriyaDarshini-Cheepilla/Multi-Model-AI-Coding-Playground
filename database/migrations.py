"""Idempotent, non-destructive SQLite schema migrations."""

from __future__ import annotations

import sqlite3

from database.schema import MIGRATION_V2_SQL, SCHEMA_SQL
from utils.helpers import utc_now_iso

MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "Core playground schema (prompts, model_responses, evaluations, test_results, app_settings)", SCHEMA_SQL),
    (2, "Benchmarking platform schema (datasets, questions, runs, results, AI judge, blind eval, exports)", MIGRATION_V2_SQL),
]


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            description TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )


def get_applied_versions(conn: sqlite3.Connection) -> set[int]:
    _ensure_migrations_table(conn)
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {int(r[0]) for r in rows}


def run_migrations(conn: sqlite3.Connection) -> list[int]:
    """Apply all pending migrations without deleting or modifying existing user rows."""
    _ensure_migrations_table(conn)
    applied = get_applied_versions(conn)
    newly_applied: list[int] = []

    for version, description, sql in MIGRATIONS:
        if version in applied:
            continue
        conn.executescript(sql)
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
            (version, description, utc_now_iso()),
        )
        newly_applied.append(version)

    return newly_applied
