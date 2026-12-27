"""Unit tests for v3 migration, score weight coverage, recomputation, pairwise votes, and dynamic filters."""

from __future__ import annotations

from pathlib import Path

import pytest

from benchmarks.dataset import seed_benchmark_dataset
from database.db import DatabaseManager
from evaluation.scoring import (
    SETTINGS_FINAL_WEIGHTS_KEY,
    compute_final_benchmark_score,
    get_configured_final_weights,
    normalize_weights,
)


def test_score_weight_coverage_and_custom_weights():
    bd = compute_final_benchmark_score(
        test_pass_rate_pct=None,
        code_quality_100=90.0,
        correctness_10=None,
        clarity_10=None,
        efficiency_100=80.0,
    )
    assert bd.weight_coverage_pct == pytest.approx(30.0)
    assert bd.score_100 == pytest.approx((90.0 * 0.20 + 80.0 * 0.10) / 0.30, rel=1e-2)

    norm = normalize_weights({"test_pass_rate": 50, "code_quality": 25, "correctness": 25, "clarity": 0, "efficiency": 0})
    assert sum(norm.values()) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        normalize_weights({"test_pass_rate": 0, "code_quality": 0, "correctness": 0, "clarity": 0, "efficiency": 0})


def test_recompute_scores_with_judge_and_pairwise_votes(tmp_path: Path):
    db = DatabaseManager(tmp_path / "v3.db")
    assert db.get_schema_versions() == [1, 2, 3]
    seed_benchmark_dataset(db)

    db.create_benchmark_run(
        run_id="bm-test-v3",
        dataset_id="core_coding_v1",
        name="Test V3",
        selected_models=[],
        selected_categories=["Python Programming"],
        selected_difficulties=["Easy"],
        selected_question_ids=["PY-001"],
        total_tasks=1,
    )
    rid = db.save_benchmark_result(
        {
            "run_id": "bm-test-v3",
            "question_id": "PY-001",
            "model_id": "openai/gpt-oss-120b",
            "model_name": "GPT-OSS 120B",
            "provider": "groq",
            "category": "Python Programming",
            "difficulty": "Easy",
            "response_content": "def reverse_words(s): return ' '.join(reversed(s.split()))",
            "latency_seconds": 1.0,
            "code_quality_score": 90.0,
            "test_pass_rate": None,
            "final_score": 90.0,
            "score_weight_coverage": 30.0,
            "status": "success",
        }
    )

    # Save AI judge evaluation and recompute — coverage should jump from 30% to 60%!
    db.save_ai_judge_evaluation(
        {
            "target_type": "benchmark_result",
            "target_id": rid,
            "run_id": "bm-test-v3",
            "question_id": "PY-001",
            "evaluated_model_id": "openai/gpt-oss-120b",
            "evaluated_model_name": "GPT-OSS 120B",
            "judge_model_id": "openai/gpt-oss-120b",
            "judge_provider": "groq",
            "correctness": 9.0,
            "completeness": 9.0,
            "code_quality": 9.0,
            "logical_consistency": 9.0,
            "clarity": 8.0,
            "instruction_adherence": 9.0,
            "overall_score": 8.8,
            "explanation": "Solid.",
        }
    )
    updated = db.recompute_benchmark_final_scores(run_id="bm-test-v3")
    assert updated == 1
    df = db.get_benchmark_results_dataframe(run_ids=["bm-test-v3"])
    assert df.iloc[0]["score_weight_coverage"] == pytest.approx(60.0)

    # Persist custom weights
    db.set_setting(SETTINGS_FINAL_WEIGHTS_KEY, {"test_pass_rate": 0.5, "code_quality": 0.5, "correctness": 0, "clarity": 0, "efficiency": 0})
    loaded_w = get_configured_final_weights(db)
    assert loaded_w["test_pass_rate"] == pytest.approx(0.5)

    # Pairwise vote & dynamic model names + date filter on Playground DF
    pid = db.create_prompt("Compare sorting", "Algorithms", created_at="2026-12-20T10:00:00+00:00")
    r1 = db.save_model_response(pid, "groq", "m1", "Alpha Model", "ok1", 0.5, 10, 20, 30, 0.001, "success", created_at="2026-12-20T10:00:00+00:00")
    r2 = db.save_model_response(pid, "groq", "m2", "Beta Model", "ok2", 0.6, 10, 20, 30, 0.001, "success", created_at="2026-12-20T10:00:00+00:00")
    vid = db.save_pairwise_vote("pw-sess-1", pid, r1, r2, r1, False, "Cleaner")
    assert vid > 0
    votes = db.list_pairwise_votes()
    assert votes[0]["winner_model_name"] == "Alpha Model"

    names = db.get_all_model_names()
    assert "Alpha Model" in names and "Beta Model" in names and "GPT-OSS 120B" in names

    assert len(db.get_analytics_dataframe(date_from="2026-12-19", date_to="2026-12-21")) == 2
    assert db.get_analytics_dataframe(date_from="2026-12-25").empty
