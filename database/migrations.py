"""Idempotent, non-destructive SQLite schema migrations."""

from __future__ import annotations

import json
import sqlite3

from database.schema import MIGRATION_V2_SQL, SCHEMA_SQL
from utils.helpers import utc_now_iso

MIGRATION_V3_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS pairwise_votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    prompt_id INTEGER NOT NULL,
    left_response_id INTEGER NOT NULL,
    right_response_id INTEGER NOT NULL,
    winner_response_id INTEGER,
    is_tie INTEGER NOT NULL DEFAULT 0,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pairwise_prompt ON pairwise_votes (prompt_id);
CREATE INDEX IF NOT EXISTS idx_pairwise_session ON pairwise_votes (session_id);
"""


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


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(str(r[1]) == column for r in rows)


def _apply_v3(conn: sqlite3.Connection) -> None:
    """Add score_weight_coverage, score_components_json, and pairwise_votes non-destructively."""
    if not _column_exists(conn, "benchmark_results", "score_weight_coverage"):
        conn.execute("ALTER TABLE benchmark_results ADD COLUMN score_weight_coverage REAL")
    if not _column_exists(conn, "benchmark_results", "score_components_json"):
        conn.execute("ALTER TABLE benchmark_results ADD COLUMN score_components_json TEXT DEFAULT '{}'")
    conn.executescript(MIGRATION_V3_TABLES_SQL)

    # Backfill score_weight_coverage cleanly for existing rows using default weights (40/20/20/10/10)
    rows = conn.execute(
        """
        SELECT id, test_pass_rate, code_quality_score, latency_seconds, status
        FROM benchmark_results
        WHERE score_weight_coverage IS NULL
        """
    ).fetchall()
    for row in rows:
        rid, test_pass, code_q, latency, status = row
        if status != "success":
            continue
        cov = 0.0
        comps: dict[str, float | None] = {
            "test_pass_rate": float(test_pass) if test_pass is not None else None,
            "code_quality": float(code_q) if code_q is not None else None,
            "correctness": None,
            "clarity": None,
            "efficiency": None,
        }
        if test_pass is not None:
            cov += 0.40
        if code_q is not None:
            cov += 0.20
        if latency is not None and float(latency) >= 0:
            cov += 0.10
            lat = float(latency)
            if lat <= 0.5:
                comps["efficiency"] = 100.0
            elif lat >= 10.0:
                comps["efficiency"] = 0.0
            else:
                comps["efficiency"] = round(100.0 * (1.0 - (lat - 0.5) / 9.5), 1)
        conn.execute(
            """
            UPDATE benchmark_results
            SET score_weight_coverage = ?, score_components_json = ?
            WHERE id = ?
            """,
            (round(cov * 100.0, 1), json.dumps(comps), int(rid)),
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

    if 1 not in applied:
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
            (1, "Core playground schema (prompts, model_responses, evaluations, test_results, app_settings)", utc_now_iso()),
        )
        newly_applied.append(1)

    if 2 not in applied:
        conn.executescript(MIGRATION_V2_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
            (2, "Benchmarking platform schema (datasets, questions, runs, results, AI judge, blind eval, exports)", utc_now_iso()),
        )
        newly_applied.append(2)

    if 3 not in applied:
        _apply_v3(conn)
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, description, applied_at) VALUES (?, ?, ?)",
            (3, "Score weight coverage tracking, score components JSON, and pairwise A/B votes table", utc_now_iso()),
        )
        newly_applied.append(3)

    return newly_applied
