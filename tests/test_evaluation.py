"""Unit tests for human evaluation, analytics metrics, code checks, and sample tasks."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from database.db import DatabaseManager
from evaluation.code_executor import DockerStatus, evaluate_code_response, validate_python_syntax
from evaluation.evaluator import calculate_overall_score, save_human_evaluation
from evaluation.metrics import (
    compute_category_performance,
    compute_model_leaderboard,
    compute_token_summary,
    compute_trend_over_time,
)
from sample_tasks.tasks import get_all_tasks, get_task_by_id, get_tasks_by_category
from utils.helpers import extract_primary_python_code, mask_api_key, sanitize_error_message


def test_weighted_overall_score_formula():
    # (10*0.40) + (8*0.25) + (6*0.15) + (9*0.20) = 4.0 + 2.0 + 0.9 + 1.8 = 8.7
    assert calculate_overall_score(10, 8, 6, 9) == 8.7
    assert calculate_overall_score(1, 1, 1, 1) == 1.0
    assert calculate_overall_score(10, 10, 10, 10) == 10.0


@pytest.mark.parametrize("bad_val", [0, -3, 10.5, 11, "not-a-number"])
def test_overall_score_rejects_invalid_inputs(bad_val):
    with pytest.raises(ValueError):
        calculate_overall_score(bad_val, 5, 5, 5)


def test_save_human_evaluation_persists(tmp_path: Path):
    db = DatabaseManager(tmp_path / "eval.db")
    pid = db.create_prompt("Reverse string", "Python Programming")
    rid = db.save_model_response(
        prompt_id=pid,
        provider="groq",
        model_id="openai/gpt-oss-120b",
        model_name="GPT-OSS 120B",
        response_content="def rev(s): return s[::-1]",
        latency_seconds=0.5,
        input_tokens=15,
        output_tokens=25,
        total_tokens=40,
        estimated_cost=0.000023,
        status="success",
    )
    saved = save_human_evaluation(db, rid, pid, 9, 8, 9, 10, feedback="Clean one-liner")
    assert saved["overall_score"] == 8.95
    assert db.get_evaluation_for_response(rid)["feedback"] == "Clean one-liner"


def test_metrics_aggregation():
    df = pd.DataFrame(
        [
            {
                "model_id": "openai/gpt-oss-120b",
                "model_name": "GPT-OSS 120B",
                "task_category": "Algorithms",
                "status": "success",
                "overall_score": 9.0,
                "correctness": 9.0,
                "code_quality": 9.0,
                "clarity": 9.0,
                "usefulness": 9.0,
                "latency_seconds": 1.2,
                "input_tokens": 100,
                "output_tokens": 200,
                "total_tokens": 300,
                "estimated_cost": 0.000175,
                "date": "2026-12-27",
            },
            {
                "model_id": "openai/gpt-oss-20b",
                "model_name": "GPT-OSS 20B",
                "task_category": "Algorithms",
                "status": "success",
                "overall_score": 7.5,
                "correctness": 8.0,
                "code_quality": 7.0,
                "clarity": 7.0,
                "usefulness": 7.5,
                "latency_seconds": 0.4,
                "input_tokens": 100,
                "output_tokens": 150,
                "total_tokens": 250,
                "estimated_cost": 0.000071,
                "date": "2026-12-27",
            },
        ]
    )
    board = compute_model_leaderboard(df)
    assert list(board["Rank"]) == [1, 2]
    assert board.iloc[0]["Model"] == "GPT-OSS 120B"

    cat = compute_category_performance(df)
    assert len(cat) == 2

    trend = compute_trend_over_time(df)
    assert len(trend) == 2

    tokens = compute_token_summary(df)
    assert len(tokens) == 2

    # Empty DataFrame safety
    empty = pd.DataFrame()
    assert compute_model_leaderboard(empty).empty
    assert compute_category_performance(empty).empty
    assert compute_trend_over_time(empty).empty
    assert compute_token_summary(empty).empty


def test_syntax_validation_and_docker_unavailable_fallback():
    ok, err = validate_python_syntax("def add(a, b):\n    return a + b\n")
    assert ok is True
    assert err is None

    bad_ok, bad_err = validate_python_syntax("def broken(:\n    pass")
    assert bad_ok is False
    assert "SyntaxError" in bad_err

    response_md = "Here is the code:\n```python\ndef add(a, b):\n    return a + b\n```"
    with patch(
        "evaluation.code_executor.check_docker_availability",
        return_value=DockerStatus(available=False, reason="Docker not installed."),
    ):
        res = evaluate_code_response(
            response_md,
            test_spec={"function_name": "add", "test_cases": [{"args": [1, 2], "expected": 3}]},
        )
    assert res.syntax_valid is True
    assert res.executed is False
    assert res.status == "sandbox_unavailable"
    assert "Docker" in res.error_message


def test_sample_tasks_loading():
    tasks = get_all_tasks()
    assert len(tasks) >= 15
    assert all("id" in t and "title" in t and "category" in t and "prompt" in t for t in tasks)

    task = get_task_by_id("algo_binary_search")
    assert task is not None
    assert task["test_spec"] is not None

    sql_tasks = get_tasks_by_category("SQL")
    assert len(sql_tasks) >= 1


def test_helpers_security_and_extraction():
    fake_key = "gsk_1234567890abcdefghij"
    assert mask_api_key(fake_key) == "gsk_********ghij"
    assert fake_key not in mask_api_key(fake_key)
    assert mask_api_key("") == "Not configured"

    msg = f"Failed auth with Authorization: Bearer {fake_key}"
    sanitized = sanitize_error_message(msg, fake_key)
    assert fake_key not in sanitized

    text = "Explanation\n```python\ndef hello():\n    return 'hi'\n```\n"
    assert "def hello():" in extract_primary_python_code(text)
