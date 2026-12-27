"""Unit tests for code extraction, output comparison, static analysis, AI judge JSON, scoring, and reliability."""

from __future__ import annotations

import json
import pytest

from evaluation.ai_judge import parse_and_validate_judge_json, run_ai_judge
from evaluation.code_executor import compare_outputs, extract_best_python_code
from evaluation.code_quality import analyze_python_quality
from evaluation.reliability import run_reliability_checks
from evaluation.scoring import (
    assign_blind_labels,
    compute_final_benchmark_score,
    normalize_latency_efficiency,
)
from models.base import ModelConfig, ModelResponse
from models.groq_provider import DemoModelProvider


def test_output_comparison_with_float_tolerance():
    assert compare_outputs(0.1 + 0.2, 0.3) is True
    assert compare_outputs([1.0000001, 2.0], [1.0, 2.0]) is True
    assert compare_outputs({"a": 0.3333333}, {"a": 1 / 3}) is True
    assert compare_outputs(True, 1) is False
    assert compare_outputs([1, 2], [2, 1]) is False


def test_extract_best_python_code_multiple_blocks():
    md = (
        "Example usage:\n```bash\npip install pytest\n```\n"
        "Helper:\n```python\nprint('hi')\n```\n"
        "Full solution:\n```python\ndef binary_search(nums, target):\n    return -1\n```\n"
    )
    extracted = extract_best_python_code(md, expected_function="binary_search")
    assert extracted is not None
    assert "def binary_search" in extracted


def test_static_code_quality_analysis():
    clean_code = (
        'def add(a: int, b: int) -> int:\n'
        '    """Return the sum of two integers."""\n'
        '    return a + b\n'
    )
    report = analyze_python_quality(clean_code)
    assert report.syntax_valid is True
    assert report.has_docstrings is True
    assert report.has_type_hints is True
    assert report.static_score_100 is not None and report.static_score_100 >= 85.0

    bad_code = "def f(x=[]):\n    try:\n        return eval(x)\n    except:\n        return None\n"
    bad_report = analyze_python_quality(bad_code)
    assert bad_report.syntax_valid is True
    assert any("Mutable default" in f for f in bad_report.findings)
    assert any("Bare `except:`" in f for f in bad_report.findings)
    assert any("Dynamic `eval()`" in f for f in bad_report.findings)


def test_ai_judge_json_validation_and_demo_guard():
    payload = {
        "correctness": 9,
        "completeness": 8,
        "code_quality": 9,
        "logical_consistency": 9,
        "clarity": 8,
        "instruction_adherence": 9,
        "overall_score": 8.7,
        "reliability_findings": [],
        "explanation": "Clean O(n) implementation addressing all edge cases.",
    }
    parsed = parse_and_validate_judge_json(f"```json\n{json.dumps(payload)}\n```")
    assert parsed.overall_score == 8.7
    assert parsed.correctness == 9

    with pytest.raises(ValueError):
        parse_and_validate_judge_json("not json at all")

    bad_range = dict(payload, correctness=12)
    with pytest.raises(ValueError):
        parse_and_validate_judge_json(json.dumps(bad_range))

    with pytest.raises(RuntimeError):
        run_ai_judge(
            DemoModelProvider(),
            ModelConfig(key="d", name="Demo", model_id="demo"),
            question="Test",
            response_content="code",
        )


def test_final_benchmark_score_never_treats_missing_as_zero():
    partial = compute_final_benchmark_score(
        test_pass_rate_pct=None,
        code_quality_100=90.0,
        correctness_10=None,
        clarity_10=None,
        efficiency_100=100.0,
    )
    assert "test_pass_rate" in partial.missing_metrics
    assert partial.available_weight == pytest.approx(0.30)
    # (90*0.20 + 100*0.10) / 0.30 = 93.33
    assert partial.score_100 == pytest.approx(93.33, rel=1e-2)

    empty = compute_final_benchmark_score()
    assert empty.score_100 is None
    assert normalize_latency_efficiency(0.3) == 100.0
    assert normalize_latency_efficiency(12.0) == 0.0


def test_blind_label_randomization_and_reliability():
    items = [{"id": 1, "model_name": "A"}, {"id": 2, "model_name": "B"}, {"id": 3, "model_name": "C"}]
    labeled = assign_blind_labels(items, seed=42)
    assert {x["blind_label"] for x in labeled} == {"Response A", "Response B", "Response C"}
    assert [x["display_order"] for x in labeled] == [1, 2, 3]

    findings = run_reliability_checks(
        response_text="All tests passed!\n```python\ndef foo():\n    # TODO\n    pass\n```",
        extracted_code="def foo():\n    # TODO\n    pass",
        expected_function="bar",
        tests_executed=False,
        expects_code=True,
    )
    cats = {f["category"] for f in findings}
    assert "missing_requirement" in cats
    assert "incomplete_solution" in cats
    assert "unsupported_claim" in cats
