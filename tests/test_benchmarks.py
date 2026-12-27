"""Unit tests for the 100-question benchmark dataset and concurrent BenchmarkEngine."""

from __future__ import annotations

import threading
from pathlib import Path

from benchmarks.dataset import (
    EXPECTED_CATEGORY_COUNTS,
    get_builtin_questions,
    seed_benchmark_dataset,
    validate_dataset,
)
from benchmarks.engine import BenchmarkEngine
from database.db import DatabaseManager
from models.base import ModelConfig, ModelResponse


def test_benchmark_dataset_exact_counts_and_validity():
    questions = get_builtin_questions()
    stats = validate_dataset(questions)
    assert stats["total"] == 100
    assert stats["by_category"] == EXPECTED_CATEGORY_COUNTS
    assert set(stats["by_difficulty"].keys()) == {"Easy", "Medium", "Hard"}
    assert stats["testable"] >= 35


def test_seed_dataset_is_idempotent(tmp_path: Path):
    db = DatabaseManager(tmp_path / "bm.db")
    s1 = seed_benchmark_dataset(db)
    s2 = seed_benchmark_dataset(db)
    assert s1["total"] == 100 and s2["total"] == 100
    db_stats = db.get_benchmark_dataset_stats()
    assert db_stats["total"] == 100
    assert db_stats["by_category"] == EXPECTED_CATEGORY_COUNTS


def test_benchmark_engine_run_pause_resume_and_isolation(tmp_path: Path):
    db = DatabaseManager(tmp_path / "engine.db")
    seed_benchmark_dataset(db)
    questions = db.list_benchmark_questions(question_ids=["PY-001", "PY-002", "PY-003"])
    models = [
        ModelConfig(key="m1", name="Model One", model_id="m/one", input_price_per_1m=0.2, output_price_per_1m=0.4),
        ModelConfig(key="m2", name="Model Two", model_id="m/two", input_price_per_1m=0.2, output_price_per_1m=0.4),
    ]

    class FakeProvider:
        provider_name = "groq"

        def generate(self, prompt, model_config, system_prompt=None):
            if model_config.model_id == "m/two" and "count_vowels" in prompt:
                return ModelResponse(
                    provider="groq",
                    model_id=model_config.model_id,
                    model_name=model_config.name,
                    status="error",
                    error_message="Simulated rate limit",
                    latency_seconds=0.1,
                )
            return ModelResponse(
                provider="groq",
                model_id=model_config.model_id,
                model_name=model_config.name,
                content=(
                    "Here is a clean solution:\n"
                    "```python\n"
                    "def solve(x: int) -> int:\n"
                    '    """Return input."""\n'
                    "    return x\n"
                    "```"
                ),
                latency_seconds=0.5,
                input_tokens=50,
                output_tokens=40,
                total_tokens=90,
                estimated_cost=0.000026,
                status="success",
            )

    engine = BenchmarkEngine(db=db, provider=FakeProvider())
    run = engine.run_benchmark(
        questions=questions,
        models=models,
        run_name="Unit Test Run",
        concurrency=2,
        run_static_analysis=True,
        run_code_tests=True,
    )
    assert run["status"] == "completed"
    assert run["total_tasks"] == 6
    assert run["completed_tasks"] == 6
    assert run["failed_tasks"] == 1

    # Test cooperative cancel produces paused status cleanly
    cancel_evt = threading.Event()
    cancel_evt.set()
    paused = engine.run_benchmark(
        questions=questions,
        models=models,
        run_name="Paused Run",
        cancel_event=cancel_evt,
    )
    assert paused["status"] == "paused"
    assert paused["completed_tasks"] == 0

    # Resume fills remaining tasks
    resumed = engine.run_benchmark(
        questions=questions,
        models=models,
        run_name="Paused Run",
        resume_run_id=paused["run_id"],
    )
    assert resumed["status"] == "completed"
    assert resumed["completed_tasks"] == 6
