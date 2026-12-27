"""SQLite persistence layer with parameterized queries and transactions."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

import pandas as pd

from database.schema import SCHEMA_SQL
from utils.helpers import utc_now_iso


class DatabaseError(Exception):
    """Raised when a database operation fails."""


class DatabaseManager:
    """Manages SQLite connections, schema initialization, and CRUD operations."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            if conn is not None:
                conn.rollback()
            raise DatabaseError(f"Database operation failed: {exc}") from exc
        finally:
            if conn is not None:
                conn.close()

    def init_db(self) -> None:
        """Create tables and indexes if they do not already exist."""
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # ------------------------------------------------------------------
    # Prompts CRUD
    # ------------------------------------------------------------------
    def create_prompt(
        self,
        content: str,
        task_category: str,
        is_demo: bool = False,
        created_at: Optional[str] = None,
    ) -> int:
        if not content or not content.strip():
            raise ValueError("Prompt content cannot be empty.")
        timestamp = created_at or utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO prompts (content, task_category, is_demo, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (content.strip(), task_category.strip(), int(is_demo), timestamp),
            )
            return int(cursor.lastrowid)

    def get_prompt(self, prompt_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM prompts WHERE id = ?",
                (int(prompt_id),),
            ).fetchone()
            return dict(row) if row else None

    def list_prompts(
        self,
        include_demo: bool = True,
        categories: Optional[list[str]] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        model_ids: Optional[list[str]] = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if not include_demo:
            clauses.append("p.is_demo = 0")
        if categories:
            placeholders = ",".join("?" for _ in categories)
            clauses.append(f"p.task_category IN ({placeholders})")
            params.extend(categories)
        if date_from:
            clauses.append("substr(p.created_at, 1, 10) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("substr(p.created_at, 1, 10) <= ?")
            params.append(date_to)
        if model_ids:
            placeholders = ",".join("?" for _ in model_ids)
            clauses.append(
                f"""
                EXISTS (
                    SELECT 1 FROM model_responses mr
                    WHERE mr.prompt_id = p.id AND mr.model_id IN ({placeholders})
                )
                """
            )
            params.extend(model_ids)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT
                p.*,
                (SELECT COUNT(*) FROM model_responses mr WHERE mr.prompt_id = p.id) AS response_count,
                (SELECT COUNT(*) FROM model_responses mr WHERE mr.prompt_id = p.id AND mr.status = 'success') AS success_count,
                (SELECT COUNT(*) FROM evaluations ev WHERE ev.prompt_id = p.id) AS evaluation_count
            FROM prompts p
            {where_sql}
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT ?
        """
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def delete_prompt(self, prompt_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM prompts WHERE id = ?", (int(prompt_id),))
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Model Responses CRUD
    # ------------------------------------------------------------------
    def save_model_response(
        self,
        prompt_id: int,
        provider: str,
        model_id: str,
        model_name: str,
        response_content: Optional[str],
        latency_seconds: Optional[float],
        input_tokens: Optional[int],
        output_tokens: Optional[int],
        total_tokens: Optional[int],
        estimated_cost: Optional[float],
        status: str,
        error_message: Optional[str] = None,
        finish_reason: Optional[str] = None,
        is_demo: bool = False,
        created_at: Optional[str] = None,
    ) -> int:
        timestamp = created_at or utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO model_responses (
                    prompt_id, provider, model_id, model_name, response_content,
                    latency_seconds, input_tokens, output_tokens, total_tokens,
                    estimated_cost, status, error_message, finish_reason, is_demo, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(prompt_id),
                    provider,
                    model_id,
                    model_name,
                    response_content,
                    latency_seconds,
                    input_tokens,
                    output_tokens,
                    total_tokens,
                    estimated_cost,
                    status,
                    error_message,
                    finish_reason,
                    int(is_demo),
                    timestamp,
                ),
            )
            return int(cursor.lastrowid)

    def get_response(self, response_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM model_responses WHERE id = ?",
                (int(response_id),),
            ).fetchone()
            return dict(row) if row else None

    def get_responses_for_prompt(self, prompt_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM model_responses
                WHERE prompt_id = ?
                ORDER BY id ASC
                """,
                (int(prompt_id),),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Evaluations CRUD
    # ------------------------------------------------------------------
    def save_evaluation(
        self,
        response_id: int,
        prompt_id: int,
        correctness: float,
        code_quality: float,
        clarity: float,
        usefulness: float,
        overall_score: float,
        feedback: str = "",
    ) -> int:
        for name, val in (
            ("correctness", correctness),
            ("code_quality", code_quality),
            ("clarity", clarity),
            ("usefulness", usefulness),
            ("overall_score", overall_score),
        ):
            if not (1.0 <= float(val) <= 10.0):
                raise ValueError(f"{name} must be between 1 and 10, got {val}.")

        now = utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM evaluations WHERE response_id = ?",
                (int(response_id),),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE evaluations
                    SET correctness = ?, code_quality = ?, clarity = ?,
                        usefulness = ?, overall_score = ?, feedback = ?, updated_at = ?
                    WHERE response_id = ?
                    """,
                    (
                        float(correctness),
                        float(code_quality),
                        float(clarity),
                        float(usefulness),
                        float(overall_score),
                        feedback.strip(),
                        now,
                        int(response_id),
                    ),
                )
                return int(existing["id"])
            cursor = conn.execute(
                """
                INSERT INTO evaluations (
                    response_id, prompt_id, correctness, code_quality,
                    clarity, usefulness, overall_score, feedback, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(response_id),
                    int(prompt_id),
                    float(correctness),
                    float(code_quality),
                    float(clarity),
                    float(usefulness),
                    float(overall_score),
                    feedback.strip(),
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def get_evaluation_for_response(self, response_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM evaluations WHERE response_id = ?",
                (int(response_id),),
            ).fetchone()
            return dict(row) if row else None

    def get_evaluations_for_prompt(self, prompt_id: int) -> dict[int, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM evaluations WHERE prompt_id = ?",
                (int(prompt_id),),
            ).fetchall()
            return {int(r["response_id"]): dict(r) for r in rows}

    def list_evaluations(self, include_demo: bool = True, limit: int = 300) -> list[dict[str, Any]]:
        demo_clause = "" if include_demo else "WHERE p.is_demo = 0"
        sql = f"""
            SELECT
                ev.*,
                mr.model_id,
                mr.model_name,
                mr.provider,
                mr.latency_seconds,
                mr.total_tokens,
                mr.estimated_cost,
                p.content AS prompt_content,
                p.task_category,
                p.is_demo
            FROM evaluations ev
            JOIN model_responses mr ON mr.id = ev.response_id
            JOIN prompts p ON p.id = ev.prompt_id
            {demo_clause}
            ORDER BY ev.updated_at DESC, ev.id DESC
            LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (int(limit),)).fetchall()
            return [dict(r) for r in rows]

    def delete_evaluation(self, evaluation_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM evaluations WHERE id = ?",
                (int(evaluation_id),),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Test Results CRUD
    # ------------------------------------------------------------------
    def save_test_result(
        self,
        response_id: int,
        prompt_id: int,
        syntax_valid: bool,
        executed: bool,
        passed_count: int,
        failed_count: int,
        execution_time_seconds: Optional[float],
        stdout: str,
        stderr: str,
        error_message: Optional[str],
        details: list[dict[str, Any]],
        status: str,
    ) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO test_results (
                    response_id, prompt_id, syntax_valid, executed,
                    passed_count, failed_count, execution_time_seconds,
                    stdout, stderr, error_message, details_json, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(response_id),
                    int(prompt_id),
                    int(syntax_valid),
                    int(executed),
                    int(passed_count),
                    int(failed_count),
                    execution_time_seconds,
                    stdout or "",
                    stderr or "",
                    error_message,
                    json.dumps(details or []),
                    status,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def get_test_results_for_response(self, response_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM test_results
                WHERE response_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (int(response_id),),
            ).fetchall()
            results = []
            for row in rows:
                item = dict(row)
                try:
                    item["details"] = json.loads(item.get("details_json") or "[]")
                except json.JSONDecodeError:
                    item["details"] = []
                results.append(item)
            return results

    def get_latest_test_results_for_prompt(self, prompt_id: int) -> dict[int, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tr.*
                FROM test_results tr
                INNER JOIN (
                    SELECT response_id, MAX(id) AS max_id
                    FROM test_results
                    WHERE prompt_id = ?
                    GROUP BY response_id
                ) latest ON tr.id = latest.max_id
                """,
                (int(prompt_id),),
            ).fetchall()
            result: dict[int, dict[str, Any]] = {}
            for row in rows:
                item = dict(row)
                try:
                    item["details"] = json.loads(item.get("details_json") or "[]")
                except json.JSONDecodeError:
                    item["details"] = []
                result[int(item["response_id"])] = item
            return result

    # ------------------------------------------------------------------
    # Settings CRUD
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?",
                (key,),
            ).fetchone()
            if not row:
                return default
            try:
                return json.loads(row["value"])
            except json.JSONDecodeError:
                return row["value"]

    def set_setting(self, key: str, value: Any) -> None:
        now = utc_now_iso()
        serialized = json.dumps(value)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, serialized, now),
            )

    def get_all_settings(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            settings: dict[str, Any] = {}
            for row in rows:
                try:
                    settings[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    settings[row["key"]] = row["value"]
            return settings

    # ------------------------------------------------------------------
    # Analytics Data Extraction
    # ------------------------------------------------------------------
    def get_analytics_dataframe(self, include_demo: bool = True) -> pd.DataFrame:
        """Return a joined DataFrame of responses, prompts, and evaluations for analytics."""
        demo_clause = "" if include_demo else "WHERE p.is_demo = 0"
        sql = f"""
            SELECT
                mr.id AS response_id,
                mr.prompt_id,
                mr.provider,
                mr.model_id,
                mr.model_name,
                mr.latency_seconds,
                mr.input_tokens,
                mr.output_tokens,
                mr.total_tokens,
                mr.estimated_cost,
                mr.status,
                mr.is_demo,
                mr.created_at,
                p.task_category,
                p.content AS prompt_content,
                ev.correctness,
                ev.code_quality,
                ev.clarity,
                ev.usefulness,
                ev.overall_score,
                ev.feedback,
                ev.updated_at AS evaluated_at
            FROM model_responses mr
            JOIN prompts p ON p.id = mr.prompt_id
            LEFT JOIN evaluations ev ON ev.response_id = mr.id
            {demo_clause}
            ORDER BY mr.created_at ASC, mr.id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
            if not rows:
                return pd.DataFrame()
            data = [dict(r) for r in rows]
            df = pd.DataFrame(data)
            df["created_dt"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
            df["date"] = df["created_dt"].dt.strftime("%Y-%m-%d")
            return df

    def get_summary_counts(self, include_demo: bool = True) -> dict[str, int]:
        """Return quick aggregate counts for header KPIs."""
        demo_clause = "" if include_demo else "WHERE is_demo = 0"
        demo_join = "" if include_demo else "WHERE p.is_demo = 0"
        with self._connect() as conn:
            prompts = conn.execute(f"SELECT COUNT(*) FROM prompts {demo_clause}").fetchone()[0]
            responses = conn.execute(f"SELECT COUNT(*) FROM model_responses {demo_clause}").fetchone()[0]
            evaluations = conn.execute(
                f"""
                SELECT COUNT(*) FROM evaluations ev
                JOIN prompts p ON p.id = ev.prompt_id
                {demo_join}
                """
            ).fetchone()[0]
            test_runs = conn.execute(
                f"""
                SELECT COUNT(*) FROM test_results tr
                JOIN prompts p ON p.id = tr.prompt_id
                {demo_join}
                """
            ).fetchone()[0]
            return {
                "prompts": int(prompts),
                "responses": int(responses),
                "evaluations": int(evaluations),
                "test_runs": int(test_runs),
            }
