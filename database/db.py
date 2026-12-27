"""SQLite persistence layer with parameterized queries, transactions, and migrations."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

import pandas as pd

from database.migrations import get_applied_versions, run_migrations
from utils.helpers import utc_now_iso


class DatabaseError(Exception):
    """Raised when a database operation fails."""


class DatabaseManager:
    """Manages SQLite connections, non-destructive migrations, and CRUD operations."""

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

    def init_db(self) -> list[int]:
        """Run all pending non-destructive schema migrations."""
        with self._connect() as conn:
            return run_migrations(conn)

    def get_schema_versions(self) -> list[int]:
        with self._connect() as conn:
            return sorted(get_applied_versions(conn))

    def check_integrity(self) -> tuple[bool, str]:
        """Run SQLite PRAGMA integrity_check."""
        with self._connect() as conn:
            rows = conn.execute("PRAGMA integrity_check;").fetchall()
            messages = [str(r[0]) for r in rows]
            ok = len(messages) == 1 and messages[0].lower() == "ok"
            return ok, "; ".join(messages)

    def backup_to(self, destination_path: str | Path) -> Path:
        """Create a consistent hot backup of the SQLite database."""
        dest = Path(destination_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(self.db_path)) as src, sqlite3.connect(str(dest)) as dst:
            src.backup(dst)
        return dest

    # ------------------------------------------------------------------
    # Prompts CRUD (v1 preserved)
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
    # Model Responses CRUD (v1 preserved)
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
    # Evaluations CRUD (v1 preserved)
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
    # Test Results CRUD (v1 preserved)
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
    # Settings CRUD (v1 preserved)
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
    # v2 Benchmark Datasets & Questions CRUD
    # ------------------------------------------------------------------
    def upsert_benchmark_dataset(
        self,
        dataset_id: str,
        name: str,
        description: str,
        version: str,
        questions: list[dict[str, Any]],
    ) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_datasets (id, name, description, version, question_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    version = excluded.version,
                    question_count = excluded.question_count,
                    updated_at = excluded.updated_at
                """,
                (dataset_id, name, description, version, len(questions), now, now),
            )
            for q in questions:
                conn.execute(
                    """
                    INSERT INTO benchmark_questions (
                        question_id, dataset_id, category, difficulty, title, prompt,
                        expected_behavior, expected_output, test_spec_json,
                        eval_instructions, is_active, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    ON CONFLICT(question_id) DO UPDATE SET
                        category = excluded.category,
                        difficulty = excluded.difficulty,
                        title = excluded.title,
                        prompt = excluded.prompt,
                        expected_behavior = excluded.expected_behavior,
                        expected_output = excluded.expected_output,
                        test_spec_json = excluded.test_spec_json,
                        eval_instructions = excluded.eval_instructions
                    """,
                    (
                        q["question_id"],
                        dataset_id,
                        q["category"],
                        q["difficulty"],
                        q["title"],
                        q["prompt"],
                        q["expected_behavior"],
                        str(q.get("expected_output", "")),
                        json.dumps(q["test_spec"]) if q.get("test_spec") else None,
                        q.get("eval_instructions", ""),
                        now,
                    ),
                )
        return len(questions)

    def _decode_question(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        raw_spec = item.get("test_spec_json")
        if raw_spec:
            try:
                item["test_spec"] = json.loads(raw_spec)
            except json.JSONDecodeError:
                item["test_spec"] = None
        else:
            item["test_spec"] = None
        return item

    def list_benchmark_questions(
        self,
        dataset_id: Optional[str] = None,
        categories: Optional[list[str]] = None,
        difficulties: Optional[list[str]] = None,
        question_ids: Optional[list[str]] = None,
        active_only: bool = True,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if active_only:
            clauses.append("is_active = 1")
        if dataset_id:
            clauses.append("dataset_id = ?")
            params.append(dataset_id)
        if categories:
            clauses.append(f"category IN ({','.join('?' for _ in categories)})")
            params.extend(categories)
        if difficulties:
            clauses.append(f"difficulty IN ({','.join('?' for _ in difficulties)})")
            params.extend(difficulties)
        if question_ids:
            clauses.append(f"question_id IN ({','.join('?' for _ in question_ids)})")
            params.extend(question_ids)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM benchmark_questions {where_sql} ORDER BY category, difficulty, question_id"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._decode_question(r) for r in rows]

    def get_benchmark_question(self, question_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM benchmark_questions WHERE question_id = ?",
                (question_id,),
            ).fetchone()
            return self._decode_question(row) if row else None

    def get_benchmark_dataset_stats(self, dataset_id: str = "core_coding_v1") -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM benchmark_questions WHERE dataset_id = ? AND is_active = 1",
                (dataset_id,),
            ).fetchone()[0]
            by_cat = conn.execute(
                """
                SELECT category, COUNT(*) AS cnt FROM benchmark_questions
                WHERE dataset_id = ? AND is_active = 1
                GROUP BY category ORDER BY cnt DESC, category ASC
                """,
                (dataset_id,),
            ).fetchall()
            by_diff = conn.execute(
                """
                SELECT difficulty, COUNT(*) AS cnt FROM benchmark_questions
                WHERE dataset_id = ? AND is_active = 1
                GROUP BY difficulty
                """,
                (dataset_id,),
            ).fetchall()
            testable = conn.execute(
                """
                SELECT COUNT(*) FROM benchmark_questions
                WHERE dataset_id = ? AND is_active = 1 AND test_spec_json IS NOT NULL
                """,
                (dataset_id,),
            ).fetchone()[0]
            return {
                "total": int(total),
                "testable": int(testable),
                "by_category": {str(r[0]): int(r[1]) for r in by_cat},
                "by_difficulty": {str(r[0]): int(r[1]) for r in by_diff},
            }

    # ------------------------------------------------------------------
    # v2 Benchmark Runs & Results CRUD
    # ------------------------------------------------------------------
    def create_benchmark_run(
        self,
        run_id: str,
        dataset_id: str,
        name: str,
        selected_models: list[dict[str, Any]],
        selected_categories: list[str],
        selected_difficulties: list[str],
        selected_question_ids: list[str],
        total_tasks: int,
        concurrency: int = 3,
        is_demo: bool = False,
    ) -> str:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_runs (
                    run_id, dataset_id, name, status,
                    selected_models_json, selected_categories_json,
                    selected_difficulties_json, selected_question_ids_json,
                    total_tasks, completed_tasks, failed_tasks,
                    concurrency, is_demo, created_at, updated_at
                )
                VALUES (?, ?, ?, 'running', ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    dataset_id,
                    name.strip(),
                    json.dumps(selected_models),
                    json.dumps(selected_categories),
                    json.dumps(selected_difficulties),
                    json.dumps(selected_question_ids),
                    int(total_tasks),
                    int(concurrency),
                    int(is_demo),
                    now,
                    now,
                ),
            )
        return run_id

    def update_benchmark_run_status(
        self,
        run_id: str,
        status: str,
        completed_tasks: Optional[int] = None,
        failed_tasks: Optional[int] = None,
    ) -> None:
        now = utc_now_iso()
        completed_at = now if status in ("completed", "cancelled", "failed") else None
        with self._connect() as conn:
            if completed_tasks is None or failed_tasks is None:
                counts = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_done,
                        SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) AS total_fail
                    FROM benchmark_results WHERE run_id = ?
                    """,
                    (run_id,),
                ).fetchone()
                completed_tasks = int(counts["total_done"] or 0)
                failed_tasks = int(counts["total_fail"] or 0)
            conn.execute(
                """
                UPDATE benchmark_runs
                SET status = ?, completed_tasks = ?, failed_tasks = ?,
                    updated_at = ?, completed_at = COALESCE(?, completed_at)
                WHERE run_id = ?
                """,
                (status, int(completed_tasks), int(failed_tasks), now, completed_at, run_id),
            )

    def _decode_run(self, row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for col, key in (
            ("selected_models_json", "selected_models"),
            ("selected_categories_json", "selected_categories"),
            ("selected_difficulties_json", "selected_difficulties"),
            ("selected_question_ids_json", "selected_question_ids"),
        ):
            try:
                item[key] = json.loads(item.get(col) or "[]")
            except json.JSONDecodeError:
                item[key] = []
        return item

    def get_benchmark_run(self, run_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM benchmark_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return self._decode_run(row) if row else None

    def list_benchmark_runs(self, include_demo: bool = True, limit: int = 100) -> list[dict[str, Any]]:
        clause = "" if include_demo else "WHERE is_demo = 0"
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM benchmark_runs {clause} ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [self._decode_run(r) for r in rows]

    def delete_benchmark_run(self, run_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM benchmark_runs WHERE run_id = ?", (run_id,))
            return cursor.rowcount > 0

    def save_benchmark_result(self, payload: dict[str, Any]) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO benchmark_results (
                    run_id, question_id, model_id, model_name, provider,
                    category, difficulty, response_content, extracted_code,
                    latency_seconds, input_tokens, output_tokens, total_tokens,
                    estimated_cost, status, error_message, syntax_valid,
                    tests_executed, passed_count, failed_count, test_pass_rate,
                    test_details_json, code_quality_score, code_quality_json,
                    reliability_json, final_score, score_weight_coverage,
                    score_components_json, is_demo, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, question_id, model_id) DO UPDATE SET
                    response_content = excluded.response_content,
                    extracted_code = excluded.extracted_code,
                    latency_seconds = excluded.latency_seconds,
                    input_tokens = excluded.input_tokens,
                    output_tokens = excluded.output_tokens,
                    total_tokens = excluded.total_tokens,
                    estimated_cost = excluded.estimated_cost,
                    status = excluded.status,
                    error_message = excluded.error_message,
                    syntax_valid = excluded.syntax_valid,
                    tests_executed = excluded.tests_executed,
                    passed_count = excluded.passed_count,
                    failed_count = excluded.failed_count,
                    test_pass_rate = excluded.test_pass_rate,
                    test_details_json = excluded.test_details_json,
                    code_quality_score = excluded.code_quality_score,
                    code_quality_json = excluded.code_quality_json,
                    reliability_json = excluded.reliability_json,
                    final_score = excluded.final_score,
                    score_weight_coverage = excluded.score_weight_coverage,
                    score_components_json = excluded.score_components_json,
                    created_at = excluded.created_at
                """,
                (
                    payload["run_id"],
                    payload["question_id"],
                    payload["model_id"],
                    payload["model_name"],
                    payload["provider"],
                    payload["category"],
                    payload["difficulty"],
                    payload.get("response_content"),
                    payload.get("extracted_code"),
                    payload.get("latency_seconds"),
                    payload.get("input_tokens"),
                    payload.get("output_tokens"),
                    payload.get("total_tokens"),
                    payload.get("estimated_cost"),
                    payload["status"],
                    payload.get("error_message"),
                    int(payload["syntax_valid"]) if payload.get("syntax_valid") is not None else None,
                    int(payload.get("tests_executed", False)),
                    payload.get("passed_count"),
                    payload.get("failed_count"),
                    payload.get("test_pass_rate"),
                    json.dumps(payload.get("test_details") or []),
                    payload.get("code_quality_score"),
                    json.dumps(payload.get("code_quality") or {}),
                    json.dumps(payload.get("reliability_findings") or []),
                    payload.get("final_score"),
                    payload.get("score_weight_coverage"),
                    json.dumps(payload.get("score_components") or {}),
                    int(payload.get("is_demo", False)),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def get_completed_pairs_for_run(self, run_id: str) -> set[tuple[str, str]]:
        """Return (question_id, model_id) pairs already recorded for a run (for safe resume)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT question_id, model_id FROM benchmark_results WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            return {(str(r[0]), str(r[1])) for r in rows}

    def list_benchmark_results(
        self,
        run_id: Optional[str] = None,
        include_demo: bool = True,
        limit: int = 2000,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if run_id:
            clauses.append("br.run_id = ?")
            params.append(run_id)
        if not include_demo:
            clauses.append("br.is_demo = 0")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT br.*, bq.title AS question_title, bq.prompt AS question_prompt,
                   bq.expected_behavior, bq.expected_output
            FROM benchmark_results br
            LEFT JOIN benchmark_questions bq ON bq.question_id = br.question_id
            {where_sql}
            ORDER BY br.created_at DESC, br.id DESC
            LIMIT ?
        """
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                for src, dst, default in (
                    ("test_details_json", "test_details", []),
                    ("code_quality_json", "code_quality", {}),
                    ("reliability_json", "reliability_findings", []),
                ):
                    try:
                        item[dst] = json.loads(item.get(src) or json.dumps(default))
                    except json.JSONDecodeError:
                        item[dst] = default
                out.append(item)
            return out

    def get_benchmark_results_dataframe(
        self,
        include_demo: bool = True,
        run_ids: Optional[list[str]] = None,
        categories: Optional[list[str]] = None,
        difficulties: Optional[list[str]] = None,
        model_ids: Optional[list[str]] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> pd.DataFrame:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_demo:
            clauses.append("br.is_demo = 0")
        if run_ids:
            clauses.append(f"br.run_id IN ({','.join('?' for _ in run_ids)})")
            params.extend(run_ids)
        if categories:
            clauses.append(f"br.category IN ({','.join('?' for _ in categories)})")
            params.extend(categories)
        if difficulties:
            clauses.append(f"br.difficulty IN ({','.join('?' for _ in difficulties)})")
            params.extend(difficulties)
        if model_ids:
            clauses.append(f"br.model_id IN ({','.join('?' for _ in model_ids)})")
            params.extend(model_ids)
        if date_from:
            clauses.append("substr(br.created_at, 1, 10) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("substr(br.created_at, 1, 10) <= ?")
            params.append(date_to)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT
                br.*,
                bq.title AS question_title,
                je.overall_score AS judge_overall_score,
                je.correctness AS judge_correctness,
                je.code_quality AS judge_code_quality,
                je.clarity AS judge_clarity,
                je.completeness AS judge_completeness,
                je.logical_consistency AS judge_logical_consistency,
                je.instruction_adherence AS judge_instruction_adherence
            FROM benchmark_results br
            LEFT JOIN benchmark_questions bq ON bq.question_id = br.question_id
            LEFT JOIN (
                SELECT a.*
                FROM ai_judge_evaluations a
                INNER JOIN (
                    SELECT target_id, MAX(id) AS max_id
                    FROM ai_judge_evaluations
                    WHERE target_type = 'benchmark_result'
                    GROUP BY target_id
                ) latest ON a.id = latest.max_id
            ) je ON je.target_id = br.id
            {where_sql}
            ORDER BY br.created_at ASC, br.id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            if not rows:
                return pd.DataFrame()
            df = pd.DataFrame([dict(r) for r in rows])
            df["created_dt"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
            df["date"] = df["created_dt"].dt.strftime("%Y-%m-%d")
            return df

    # ------------------------------------------------------------------
    # v2 AI Judge & Blind Evaluations CRUD
    # ------------------------------------------------------------------
    def save_ai_judge_evaluation(self, payload: dict[str, Any]) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO ai_judge_evaluations (
                    target_type, target_id, prompt_id, run_id, question_id,
                    evaluated_model_id, evaluated_model_name,
                    judge_model_id, judge_provider, blind_label,
                    correctness, completeness, code_quality, logical_consistency,
                    clarity, instruction_adherence, overall_score,
                    reliability_findings_json, explanation, raw_json,
                    test_results_provided, is_demo, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["target_type"],
                    int(payload["target_id"]),
                    payload.get("prompt_id"),
                    payload.get("run_id"),
                    payload.get("question_id"),
                    payload.get("evaluated_model_id"),
                    payload.get("evaluated_model_name"),
                    payload["judge_model_id"],
                    payload["judge_provider"],
                    payload.get("blind_label", ""),
                    payload.get("correctness"),
                    payload.get("completeness"),
                    payload.get("code_quality"),
                    payload.get("logical_consistency"),
                    payload.get("clarity"),
                    payload.get("instruction_adherence"),
                    payload.get("overall_score"),
                    json.dumps(payload.get("reliability_findings") or []),
                    payload.get("explanation", ""),
                    json.dumps(payload.get("raw_json") or {}),
                    int(payload.get("test_results_provided", False)),
                    int(payload.get("is_demo", False)),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def list_ai_judge_evaluations(
        self,
        include_demo: bool = True,
        target_type: Optional[str] = None,
        run_id: Optional[str] = None,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_demo:
            clauses.append("is_demo = 0")
        if target_type:
            clauses.append("target_type = ?")
            params.append(target_type)
        if run_id:
            clauses.append("run_id = ?")
            params.append(run_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM ai_judge_evaluations {where_sql} ORDER BY created_at DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                try:
                    item["reliability_findings"] = json.loads(item.get("reliability_findings_json") or "[]")
                except json.JSONDecodeError:
                    item["reliability_findings"] = []
                out.append(item)
            return out

    def save_blind_evaluation(
        self,
        session_id: str,
        target_type: str,
        target_id: int,
        blind_label: str,
        display_order: int,
        correctness: float,
        code_quality: float,
        clarity: float,
        usefulness: float,
        overall_score: float,
        feedback: str = "",
    ) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO blind_evaluations (
                    session_id, target_type, target_id, blind_label, display_order,
                    correctness, code_quality, clarity, usefulness, overall_score,
                    feedback, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    target_type,
                    int(target_id),
                    blind_label,
                    int(display_order),
                    float(correctness),
                    float(code_quality),
                    float(clarity),
                    float(usefulness),
                    float(overall_score),
                    feedback.strip(),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def list_blind_evaluations(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM blind_evaluations ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def recompute_benchmark_final_scores(
        self,
        run_id: Optional[str] = None,
        weights: Optional[dict[str, float]] = None,
    ) -> int:
        """Recompute final_score & score_weight_coverage merging objective metrics with latest AI Judge scores."""
        from evaluation.scoring import (
            compute_final_benchmark_score,
            get_configured_final_weights,
            normalize_latency_efficiency,
        )

        active_weights = weights or get_configured_final_weights(self)
        clause = "WHERE br.run_id = ?" if run_id else ""
        params = (run_id,) if run_id else ()
        updated = 0
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    br.id, br.status, br.test_pass_rate, br.code_quality_score, br.latency_seconds,
                    je.correctness AS judge_correctness, je.clarity AS judge_clarity
                FROM benchmark_results br
                LEFT JOIN (
                    SELECT a.*
                    FROM ai_judge_evaluations a
                    INNER JOIN (
                        SELECT target_id, MAX(id) AS max_id
                        FROM ai_judge_evaluations
                        WHERE target_type = 'benchmark_result'
                        GROUP BY target_id
                    ) latest ON a.id = latest.max_id
                ) je ON je.target_id = br.id
                {clause}
                """,
                params,
            ).fetchall()
            for r in rows:
                if r["status"] != "success":
                    continue
                eff = normalize_latency_efficiency(r["latency_seconds"])
                bd = compute_final_benchmark_score(
                    test_pass_rate_pct=r["test_pass_rate"],
                    code_quality_100=r["code_quality_score"],
                    correctness_10=r["judge_correctness"],
                    clarity_10=r["judge_clarity"],
                    efficiency_100=eff,
                    weights=active_weights,
                )
                conn.execute(
                    """
                    UPDATE benchmark_results
                    SET final_score = ?, score_weight_coverage = ?, score_components_json = ?
                    WHERE id = ?
                    """,
                    (bd.score_100, bd.weight_coverage_pct, json.dumps(bd.components), int(r["id"])),
                )
                updated += 1
        return updated

    def save_pairwise_vote(
        self,
        session_id: str,
        prompt_id: int,
        left_response_id: int,
        right_response_id: int,
        winner_response_id: Optional[int],
        is_tie: bool = False,
        notes: str = "",
    ) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO pairwise_votes (
                    session_id, prompt_id, left_response_id, right_response_id,
                    winner_response_id, is_tie, notes, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    int(prompt_id),
                    int(left_response_id),
                    int(right_response_id),
                    int(winner_response_id) if winner_response_id is not None else None,
                    int(is_tie),
                    notes.strip(),
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def list_pairwise_votes(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    pv.*,
                    mr_l.model_name AS left_model_name,
                    mr_r.model_name AS right_model_name,
                    mr_w.model_name AS winner_model_name
                FROM pairwise_votes pv
                LEFT JOIN model_responses mr_l ON mr_l.id = pv.left_response_id
                LEFT JOIN model_responses mr_r ON mr_r.id = pv.right_response_id
                LEFT JOIN model_responses mr_w ON mr_w.id = pv.winner_response_id
                ORDER BY pv.created_at DESC, pv.id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_all_model_names(self, include_demo: bool = True) -> list[str]:
        """Return distinct model names recorded across benchmark_results and model_responses."""
        clause = "" if include_demo else "WHERE is_demo = 0"
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT DISTINCT model_name FROM benchmark_results {clause}
                UNION
                SELECT DISTINCT model_name FROM model_responses {clause}
                ORDER BY model_name ASC
                """
            ).fetchall()
            return [str(r[0]) for r in rows if r[0]]

    # ------------------------------------------------------------------
    # v2 Export History CRUD
    # ------------------------------------------------------------------
    def log_export(
        self,
        export_type: str,
        filename: str,
        record_count: int,
        filters: Optional[dict[str, Any]] = None,
    ) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO export_history (export_type, filename, record_count, filters_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (export_type, filename, int(record_count), json.dumps(filters or {}), now),
            )
            return int(cursor.lastrowid)

    def list_export_history(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM export_history ORDER BY created_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Analytics Data Extraction (v1 preserved + extended)
    # ------------------------------------------------------------------
    def get_analytics_dataframe(
        self,
        include_demo: bool = True,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> pd.DataFrame:
        """Return a joined DataFrame of playground responses, prompts, and evaluations."""
        clauses: list[str] = []
        params: list[Any] = []
        if not include_demo:
            clauses.append("p.is_demo = 0")
        if date_from:
            clauses.append("substr(mr.created_at, 1, 10) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("substr(mr.created_at, 1, 10) <= ?")
            params.append(date_to)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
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
                ev.updated_at AS evaluated_at,
                je.overall_score AS judge_overall_score
            FROM model_responses mr
            JOIN prompts p ON p.id = mr.prompt_id
            LEFT JOIN evaluations ev ON ev.response_id = mr.id
            LEFT JOIN (
                SELECT a.*
                FROM ai_judge_evaluations a
                INNER JOIN (
                    SELECT target_id, MAX(id) AS max_id
                    FROM ai_judge_evaluations
                    WHERE target_type = 'response'
                    GROUP BY target_id
                ) latest ON a.id = latest.max_id
            ) je ON je.target_id = mr.id
            {where_sql}
            ORDER BY mr.created_at ASC, mr.id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            if not rows:
                return pd.DataFrame()
            df = pd.DataFrame([dict(r) for r in rows])
            df["created_dt"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True)
            df["date"] = df["created_dt"].dt.strftime("%Y-%m-%d")
            return df

    def get_summary_counts(self, include_demo: bool = True) -> dict[str, int]:
        """Return quick aggregate counts for sidebar and Home KPIs."""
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
            bm_questions = conn.execute("SELECT COUNT(*) FROM benchmark_questions WHERE is_active = 1").fetchone()[0]
            bm_runs = conn.execute(f"SELECT COUNT(*) FROM benchmark_runs {demo_clause}").fetchone()[0]
            bm_results = conn.execute(f"SELECT COUNT(*) FROM benchmark_results {demo_clause}").fetchone()[0]
            judge_evals = conn.execute(f"SELECT COUNT(*) FROM ai_judge_evaluations {demo_clause}").fetchone()[0]
            exports = conn.execute("SELECT COUNT(*) FROM export_history").fetchone()[0]
            return {
                "prompts": int(prompts),
                "responses": int(responses),
                "evaluations": int(evaluations),
                "test_runs": int(test_runs),
                "benchmark_questions": int(bm_questions),
                "benchmark_runs": int(bm_runs),
                "benchmark_results": int(bm_results),
                "judge_evals": int(judge_evals),
                "exports": int(exports),
            }
