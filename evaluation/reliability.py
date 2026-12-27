"""Heuristic reliability evaluation findings.

IMPORTANT: These are automated static evaluation findings to assist reviewers,
NOT guaranteed hallucination detection.
"""

from __future__ import annotations

import ast
import re
from typing import Any, Optional

_PLACEHOLDER_PATTERNS = [
    (re.compile(r"\bTODO\b|\bFIXME\b", re.IGNORECASE), "Contains TODO/FIXME placeholder."),
    (re.compile(r"\bNotImplementedError\b"), "Raises NotImplementedError (incomplete solution)."),
    (re.compile(r"^\s*\.\.\.\s*$", re.MULTILINE), "Contains ellipsis (`...`) stub body."),
]

_UNSUPPORTED_TEST_CLAIM_RE = re.compile(
    r"\b(all\s+tests?\s+pass(ed)?|verified\s+by\s+running|100%\s+test\s+pass)\b",
    re.IGNORECASE,
)


def run_reliability_checks(
    response_text: Optional[str],
    extracted_code: Optional[str],
    expected_function: Optional[str] = None,
    tests_executed: bool = False,
    test_passed: Optional[bool] = None,
    expects_code: bool = True,
) -> list[dict[str, str]]:
    """Return structured heuristic evaluation findings (not guaranteed hallucination detection)."""
    findings: list[dict[str, str]] = []
    text = (response_text or "").strip()

    if not text:
        return [{"severity": "high", "category": "incomplete", "message": "Empty response content."}]

    if expects_code and not extracted_code:
        findings.append({
            "severity": "medium",
            "category": "missing_requirement",
            "message": "Task expects Python code, but no Python code block was extracted.",
        })

    if extracted_code:
        for pattern, msg in _PLACEHOLDER_PATTERNS:
            if pattern.search(extracted_code):
                findings.append({
                    "severity": "medium",
                    "category": "incomplete_solution",
                    "message": msg,
                })

        try:
            tree = ast.parse(extracted_code)
            if expected_function:
                defined = {
                    n.name for n in ast.walk(tree)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                }
                if expected_function not in defined:
                    findings.append({
                        "severity": "high",
                        "category": "missing_requirement",
                        "message": f"Expected function/class `{expected_function}` was not defined in extracted code.",
                    })
        except SyntaxError:
            findings.append({
                "severity": "high",
                "category": "syntax_error",
                "message": "Extracted Python code fails syntax parsing.",
            })

    if _UNSUPPORTED_TEST_CLAIM_RE.search(text) and (not tests_executed or test_passed is False):
        findings.append({
            "severity": "medium",
            "category": "unsupported_claim",
            "message": (
                "Response claims tests pass or were verified, but automated tests "
                f"{'failed' if test_passed is False else 'were not executed in this evaluation'}."
            ),
        })

    if extracted_code and expected_function and expected_function not in text.replace(extracted_code, ""):
        # Very mild informational note only if explanation omits function context entirely
        if len(text.replace(extracted_code, "").strip()) < 20:
            findings.append({
                "severity": "info",
                "category": "missing_explanation",
                "message": "Response provides minimal explanation alongside the code.",
            })

    return findings
