"""Human evaluation scoring and validation logic.

Formula:
Overall Score = (Correctness * 0.40) + (Code Quality * 0.25) + (Clarity * 0.15) + (Usefulness * 0.20)

Human evaluation is kept strictly separate from automated test execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from config import EVALUATION_WEIGHTS
from database.db import DatabaseManager


@dataclass(frozen=True)
class EvaluationInput:
    """Validated human evaluation input for a single model response."""

    correctness: float
    code_quality: float
    clarity: float
    usefulness: float
    feedback: str = ""

    @property
    def overall_score(self) -> float:
        return calculate_overall_score(
            correctness=self.correctness,
            code_quality=self.code_quality,
            clarity=self.clarity,
            usefulness=self.usefulness,
        )


def validate_criterion_score(name: str, value: Any) -> float:
    """Validate that a criterion score is numeric and within [1, 10]."""
    try:
        score = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number between 1 and 10.") from exc
    if score < 1.0 or score > 10.0:
        raise ValueError(f"{name} must be between 1 and 10 (got {score}).")
    return round(score, 2)


def calculate_overall_score(
    correctness: float,
    code_quality: float,
    clarity: float,
    usefulness: float,
) -> float:
    """Compute weighted overall evaluation score out of 10."""
    c = validate_criterion_score("Correctness", correctness)
    q = validate_criterion_score("Code Quality", code_quality)
    cl = validate_criterion_score("Clarity", clarity)
    u = validate_criterion_score("Usefulness", usefulness)

    total = (
        c * EVALUATION_WEIGHTS["correctness"]
        + q * EVALUATION_WEIGHTS["code_quality"]
        + cl * EVALUATION_WEIGHTS["clarity"]
        + u * EVALUATION_WEIGHTS["usefulness"]
    )
    return round(total, 2)


def save_human_evaluation(
    db: DatabaseManager,
    response_id: int,
    prompt_id: int,
    correctness: float,
    code_quality: float,
    clarity: float,
    usefulness: float,
    feedback: str = "",
) -> dict[str, Any]:
    """Validate and persist a human evaluation record to SQLite."""
    c = validate_criterion_score("Correctness", correctness)
    q = validate_criterion_score("Code Quality", code_quality)
    cl = validate_criterion_score("Clarity", clarity)
    u = validate_criterion_score("Usefulness", usefulness)
    overall = calculate_overall_score(c, q, cl, u)

    eval_id = db.save_evaluation(
        response_id=response_id,
        prompt_id=prompt_id,
        correctness=c,
        code_quality=q,
        clarity=cl,
        usefulness=u,
        overall_score=overall,
        feedback=(feedback or "").strip(),
    )
    return {
        "id": eval_id,
        "response_id": response_id,
        "prompt_id": prompt_id,
        "correctness": c,
        "code_quality": q,
        "clarity": cl,
        "usefulness": u,
        "overall_score": overall,
        "feedback": (feedback or "").strip(),
    }
