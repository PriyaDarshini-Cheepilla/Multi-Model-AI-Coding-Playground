"""Concurrent multi-model benchmarking execution engine with pause/cancel/resume."""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from benchmarks.dataset import DATASET_ID
from database.db import DatabaseManager
from evaluation.code_executor import evaluate_code_response, extract_best_python_code
from evaluation.code_quality import analyze_python_quality
from evaluation.reliability import run_reliability_checks
from evaluation.scoring import (
    compute_final_benchmark_score,
    get_configured_final_weights,
    normalize_latency_efficiency,
)
from models.base import BaseModelProvider, ModelConfig


def generate_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    short = uuid.uuid4().hex[:6]
    return f"bm-{stamp}-{short}"


class BenchmarkEngine:
    """Executes benchmark suites concurrently with rate-limit respect and DB persistence."""

    def __init__(
        self,
        db: DatabaseManager,
        provider: BaseModelProvider,
        docker_image: str = "playground-python-sandbox:latest",
        code_timeout_seconds: int = 5,
    ) -> None:
        self.db = db
        self.provider = provider
        self.docker_image = docker_image
        self.code_timeout_seconds = code_timeout_seconds

    def _execute_single(
        self,
        run_id: str,
        question: dict[str, Any],
        model: ModelConfig,
        run_static_analysis: bool = True,
        run_code_tests: bool = True,
    ) -> dict[str, Any]:
        resp = self.provider.generate(prompt=question["prompt"], model_config=model)
        test_spec = question.get("test_spec")
        expected_fn = test_spec.get("function_name") if test_spec else None

        extracted_code = None
        syntax_valid = None
        tests_executed = False
        passed_count = None
        failed_count = None
        test_pass_rate = None
        test_details: list[dict[str, Any]] = []
        code_quality_score = None
        code_quality_dict: dict[str, Any] = {}
        reliability_findings: list[dict[str, str]] = []
        final_score = None
        score_weight_coverage = None
        score_components: dict[str, Any] = {}

        if resp.is_success and resp.content:
            extracted_code = extract_best_python_code(resp.content, expected_function=expected_fn)
            if run_code_tests:
                test_res = evaluate_code_response(
                    response_text=resp.content,
                    test_spec=test_spec,
                    docker_image=self.docker_image,
                    timeout_seconds=self.code_timeout_seconds,
                )
                syntax_valid = test_res.syntax_valid if test_res.status != "no_code" else False
                tests_executed = test_res.executed
                if test_res.executed:
                    passed_count = test_res.passed_count
                    failed_count = test_res.failed_count
                    test_pass_rate = test_res.pass_percentage
                test_details = test_res.details

            if run_static_analysis and extracted_code:
                q_report = analyze_python_quality(extracted_code)
                code_quality_score = q_report.static_score_100
                code_quality_dict = q_report.to_dict()
                if syntax_valid is None:
                    syntax_valid = q_report.syntax_valid

            expects_code = bool(test_spec) or question["category"] in (
                "Python Programming", "Data Structures", "Algorithms", "Debugging", "Code Optimization"
            )
            reliability_findings = run_reliability_checks(
                response_text=resp.content,
                extracted_code=extracted_code,
                expected_function=expected_fn,
                tests_executed=tests_executed,
                test_passed=(failed_count == 0 and (passed_count or 0) > 0) if tests_executed else None,
                expects_code=expects_code,
            )

            eff = normalize_latency_efficiency(resp.latency_seconds)
            weights = get_configured_final_weights(self.db)
            score_bd = compute_final_benchmark_score(
                test_pass_rate_pct=test_pass_rate,
                code_quality_100=code_quality_score,
                correctness_10=None,  # Kept separate until human or AI judge rates it
                clarity_10=None,
                efficiency_100=eff,
                weights=weights,
            )
            final_score = score_bd.score_100
            score_weight_coverage = score_bd.weight_coverage_pct
            score_components = score_bd.components

        payload = {
            "run_id": run_id,
            "question_id": question["question_id"],
            "model_id": model.model_id,
            "model_name": resp.model_name,
            "provider": resp.provider,
            "category": question["category"],
            "difficulty": question["difficulty"],
            "response_content": resp.content,
            "extracted_code": extracted_code,
            "latency_seconds": resp.latency_seconds,
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "total_tokens": resp.total_tokens,
            "estimated_cost": resp.estimated_cost,
            "status": resp.status,
            "error_message": resp.error_message,
            "syntax_valid": syntax_valid,
            "tests_executed": tests_executed,
            "passed_count": passed_count,
            "failed_count": failed_count,
            "test_pass_rate": test_pass_rate,
            "test_details": test_details,
            "code_quality_score": code_quality_score,
            "code_quality": code_quality_dict,
            "reliability_findings": reliability_findings,
            "final_score": final_score,
            "score_weight_coverage": score_weight_coverage,
            "score_components": score_components,
            "is_demo": resp.is_demo,
        }
        self.db.save_benchmark_result(payload)
        return payload

    def run_benchmark(
        self,
        *,
        questions: list[dict[str, Any]],
        models: list[ModelConfig],
        run_name: str,
        concurrency: int = 3,
        delay_between_batches_seconds: float = 0.0,
        run_static_analysis: bool = True,
        run_code_tests: bool = True,
        resume_run_id: Optional[str] = None,
        cancel_event: Optional[threading.Event] = None,
        progress_callback: Optional[Callable[[int, int, dict[str, Any]], None]] = None,
    ) -> dict[str, Any]:
        """Run or resume a benchmark suite with cooperative pause/cancel and rate-limit pacing."""
        if not questions:
            raise ValueError("No benchmark questions selected.")
        if not models:
            raise ValueError("No AI models selected.")

        is_demo = self.provider.provider_name == "demo"
        all_tasks = [(q, m) for q in questions for m in models]

        if resume_run_id:
            run_id = resume_run_id
            done_pairs = self.db.get_completed_pairs_for_run(run_id)
            pending = [(q, m) for (q, m) in all_tasks if (q["question_id"], m.model_id) not in done_pairs]
            self.db.update_benchmark_run_status(run_id, "running")
        else:
            run_id = generate_run_id()
            self.db.create_benchmark_run(
                run_id=run_id,
                dataset_id=DATASET_ID,
                name=run_name or f"Benchmark {run_id}",
                selected_models=[m.to_dict() for m in models],
                selected_categories=sorted({q["category"] for q in questions}),
                selected_difficulties=sorted({q["difficulty"] for q in questions}),
                selected_question_ids=[q["question_id"] for q in questions],
                total_tasks=len(all_tasks),
                concurrency=max(1, min(int(concurrency), 6)),
                is_demo=is_demo,
            )
            pending = all_tasks

        completed = len(all_tasks) - len(pending)
        failed = 0
        cancelled = False
        batch_size = max(1, min(int(concurrency), 6))

        for start_idx in range(0, len(pending), batch_size):
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            run_row = self.db.get_benchmark_run(run_id)
            if run_row and run_row["status"] in ("paused", "cancelled"):
                cancelled = True
                break

            batch = pending[start_idx : start_idx + batch_size]
            with ThreadPoolExecutor(max_workers=len(batch)) as executor:
                future_map = {
                    executor.submit(
                        self._execute_single,
                        run_id,
                        q,
                        m,
                        run_static_analysis,
                        run_code_tests,
                    ): (q, m)
                    for (q, m) in batch
                }
                for future in as_completed(future_map):
                    q, m = future_map[future]
                    try:
                        result = future.result()
                        if result["status"] != "success":
                            failed += 1
                    except Exception as exc:
                        failed += 1
                        result = {
                            "run_id": run_id,
                            "question_id": q["question_id"],
                            "model_id": m.model_id,
                            "model_name": m.name,
                            "provider": self.provider.provider_name,
                            "category": q["category"],
                            "difficulty": q["difficulty"],
                            "status": "error",
                            "error_message": str(exc),
                            "is_demo": is_demo,
                        }
                        self.db.save_benchmark_result(result)
                    completed += 1
                    self.db.update_benchmark_run_status(run_id, "running")
                    if progress_callback is not None:
                        progress_callback(completed, len(all_tasks), result)

            if delay_between_batches_seconds > 0 and (start_idx + batch_size) < len(pending):
                time.sleep(min(10.0, float(delay_between_batches_seconds)))

        final_status = "paused" if cancelled else "completed"
        self.db.update_benchmark_run_status(run_id, final_status)
        return self.db.get_benchmark_run(run_id) or {"run_id": run_id, "status": final_status}
