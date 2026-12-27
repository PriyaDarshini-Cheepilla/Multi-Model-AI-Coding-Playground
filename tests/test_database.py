"""Unit tests for SQLite database operations, history filtering, and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from database.db import DatabaseManager


@pytest.fixture
def temp_db(tmp_path: Path) -> DatabaseManager:
    return DatabaseManager(tmp_path / "test_playground.db")


def test_prompt_and_response_crud(temp_db: DatabaseManager):
    pid = temp_db.create_prompt("Write binary search in Python.", "Algorithms", is_demo=False)
    prompt = temp_db.get_prompt(pid)
    assert prompt is not None
    assert prompt["task_category"] == "Algorithms"
    assert prompt["is_demo"] == 0

    rid = temp_db.save_model_response(
        prompt_id=pid,
        provider="groq",
        model_id="openai/gpt-oss-120b",
        model_name="GPT-OSS 120B",
        response_content="```python\ndef binary_search(a, t): ...\n```",
        latency_seconds=1.24,
        input_tokens=40,
        output_tokens=120,
        total_tokens=160,
        estimated_cost=0.000098,
        status="success",
    )
    responses = temp_db.get_responses_for_prompt(pid)
    assert len(responses) == 1
    assert responses[0]["id"] == rid
    assert responses[0]["total_tokens"] == 160


def test_history_filtering_and_cascade_delete(temp_db: DatabaseManager):
    p1 = temp_db.create_prompt("SQL optimization task", "SQL", is_demo=False, created_at="2026-12-01T10:00:00+00:00")
    p2 = temp_db.create_prompt("Demo python task", "Python Programming", is_demo=True, created_at="2026-12-10T10:00:00+00:00")

    temp_db.save_model_response(
        prompt_id=p1,
        provider="groq",
        model_id="openai/gpt-oss-120b",
        model_name="GPT-OSS 120B",
        response_content="SELECT ...",
        latency_seconds=0.8,
        input_tokens=20,
        output_tokens=50,
        total_tokens=70,
        estimated_cost=0.000042,
        status="success",
    )
    temp_db.save_model_response(
        prompt_id=p2,
        provider="demo",
        model_id="openai/gpt-oss-20b",
        model_name="GPT-OSS 20B [DEMO]",
        response_content="Mock",
        latency_seconds=0.2,
        input_tokens=None,
        output_tokens=None,
        total_tokens=None,
        estimated_cost=None,
        status="success",
        is_demo=True,
    )

    live_only = temp_db.list_prompts(include_demo=False)
    assert [p["id"] for p in live_only] == [p1]

    sql_only = temp_db.list_prompts(categories=["SQL"])
    assert [p["id"] for p in sql_only] == [p1]

    date_filtered = temp_db.list_prompts(date_from="2026-12-05")
    assert [p["id"] for p in date_filtered] == [p2]

    model_filtered = temp_db.list_prompts(model_ids=["openai/gpt-oss-120b"])
    assert [p["id"] for p in model_filtered] == [p1]

    # Cascade delete
    assert temp_db.delete_prompt(p1) is True
    assert temp_db.get_prompt(p1) is None
    assert temp_db.get_responses_for_prompt(p1) == []


def test_evaluation_upsert_and_analytics_df(temp_db: DatabaseManager):
    pid = temp_db.create_prompt("Implement merge sort", "Algorithms", is_demo=False)
    rid = temp_db.save_model_response(
        prompt_id=pid,
        provider="groq",
        model_id="qwen/qwen3.8-27b",
        model_name="Qwen 3.8 27B",
        response_content="def merge_sort(arr): ...",
        latency_seconds=0.95,
        input_tokens=50,
        output_tokens=200,
        total_tokens=250,
        estimated_cost=0.00084,
        status="success",
    )

    ev_id1 = temp_db.save_evaluation(rid, pid, 8, 9, 7, 8, 8.1, "Good solution")
    ev_id2 = temp_db.save_evaluation(rid, pid, 9, 9, 8, 9, 8.85, "Updated after review")
    assert ev_id1 == ev_id2

    saved = temp_db.get_evaluation_for_response(rid)
    assert saved is not None
    assert saved["overall_score"] == pytest.approx(8.85)
    assert saved["feedback"] == "Updated after review"

    df = temp_db.get_analytics_dataframe(include_demo=False)
    assert len(df) == 1
    assert df.iloc[0]["overall_score"] == pytest.approx(8.85)


def test_test_results_and_settings_persistence(temp_db: DatabaseManager):
    pid = temp_db.create_prompt("Sort list", "Python Programming")
    rid = temp_db.save_model_response(
        prompt_id=pid,
        provider="groq",
        model_id="openai/gpt-oss-20b",
        model_name="GPT-OSS 20B",
        response_content="def f(x): return sorted(x)",
        latency_seconds=0.4,
        input_tokens=10,
        output_tokens=20,
        total_tokens=30,
        estimated_cost=0.00001,
        status="success",
    )
    tr_id = temp_db.save_test_result(
        response_id=rid,
        prompt_id=pid,
        syntax_valid=True,
        executed=False,
        passed_count=0,
        failed_count=0,
        execution_time_seconds=None,
        stdout="",
        stderr="",
        error_message="Docker unavailable",
        details=[],
        status="sandbox_unavailable",
    )
    assert tr_id > 0
    latest = temp_db.get_latest_test_results_for_prompt(pid)
    assert latest[rid]["status"] == "sandbox_unavailable"

    temp_db.set_setting("demo_mode", True)
    assert temp_db.get_setting("demo_mode") is True
    assert temp_db.get_setting("missing_key", "fallback") == "fallback"


def test_empty_analytics_and_validation(temp_db: DatabaseManager):
    assert temp_db.get_analytics_dataframe().empty
    with pytest.raises(ValueError):
        temp_db.create_prompt("   ", "Algorithms")
    counts = temp_db.get_summary_counts()
    assert counts == {
        "prompts": 0,
        "responses": 0,
        "evaluations": 0,
        "test_runs": 0,
        "benchmark_questions": 0,
        "benchmark_runs": 0,
        "benchmark_results": 0,
        "judge_evals": 0,
        "exports": 0,
    }
