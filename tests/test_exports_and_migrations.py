"""Unit tests for DB migrations, leaderboard ranking, CSV/JSON/PDF exports, and backup."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

from database.db import DatabaseManager
from evaluation.metrics import (
    build_model_comparison_insights,
    compute_benchmark_highlights,
    compute_benchmark_leaderboard,
)
from utils.exporter import export_dataframe_csv, export_json_bytes, generate_pdf_report


def test_non_destructive_migration_preserves_v1_rows(tmp_path: Path):
    db_file = tmp_path / "legacy.db"
    # Simulate an existing v1 database with user data
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "CREATE TABLE prompts (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, task_category TEXT NOT NULL, is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO prompts (content, task_category, is_demo, created_at) VALUES (?, ?, ?, ?)",
        ("Legacy user prompt", "Python Programming", 0, "2026-12-01T00:00:00+00:00"),
    )
    conn.commit()
    conn.close()

    # Open with v2 DatabaseManager — should migrate cleanly without deleting legacy row
    db = DatabaseManager(db_file)
    assert db.get_schema_versions() == [1, 2, 3]
    assert len(db.list_prompts()) == 1
    assert db.list_prompts()[0]["content"] == "Legacy user prompt"
    ok, msg = db.check_integrity()
    assert ok is True and msg.lower() == "ok"

    backup = db.backup_to(tmp_path / "backup.db")
    assert backup.exists() and backup.stat().st_size > 0


def test_leaderboard_highlights_insights_and_exports(tmp_path: Path):
    df = pd.DataFrame(
        [
            {
                "model_id": "m1", "model_name": "GPT-OSS 120B", "category": "Algorithms",
                "difficulty": "Medium", "status": "success", "final_score": 92.0,
                "test_pass_rate": 100.0, "code_quality_score": 90.0, "judge_overall_score": 9.0,
                "latency_seconds": 0.9, "total_tokens": 250, "estimated_cost": 0.00012,
            },
            {
                "model_id": "m2", "model_name": "GPT-OSS 20B", "category": "Algorithms",
                "difficulty": "Medium", "status": "success", "final_score": 78.0,
                "test_pass_rate": 75.0, "code_quality_score": 80.0, "judge_overall_score": 7.5,
                "latency_seconds": 0.5, "total_tokens": 200, "estimated_cost": 0.00005,
            },
        ]
    )
    board = compute_benchmark_leaderboard(df, min_samples=1)
    assert board.iloc[0]["Model"] == "GPT-OSS 120B"
    assert board.iloc[0]["Confidence"] == "Low (small N)"

    # Filter out insufficient sample sizes
    assert compute_benchmark_leaderboard(df, min_samples=5).empty

    hl = compute_benchmark_highlights(df, min_samples=1)
    assert hl["Fastest Model"]["model"] == "GPT-OSS 20B"
    assert hl["Lowest Est. Cost"]["model"] == "GPT-OSS 20B"
    assert hl["Highest Test Pass Rate"]["model"] == "GPT-OSS 120B"

    insights = build_model_comparison_insights(df)
    assert len(insights) == 2

    csv_bytes = export_dataframe_csv(board)
    assert b"GPT-OSS 120B" in csv_bytes

    json_bytes = export_json_bytes({"insights": insights})
    assert json.loads(json_bytes.decode("utf-8"))["insights"]

    pdf_bytes = generate_pdf_report(
        title="Test AI Benchmark Report",
        summary_stats={"Total Results": 2, "Models Ranked": 2},
        leaderboard_df=board,
        insights=insights,
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000
