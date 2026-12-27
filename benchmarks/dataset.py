"""Structured 100-question benchmark dataset loader, validator, and DB seeder."""

from __future__ import annotations

from collections import Counter
from typing import Any

from benchmarks.questions_part1 import QUESTIONS_PART_1
from benchmarks.questions_part2 import QUESTIONS_PART_2
from database.db import DatabaseManager

DATASET_ID = "core_coding_v1"
DATASET_NAME = "Core Software Engineering Benchmark v1"
DATASET_DESCRIPTION = (
    "100 curated coding, data structures, algorithms, debugging, SQL, logical reasoning, "
    "code optimization, and software engineering questions across Easy, Medium, and Hard difficulties."
)
DATASET_VERSION = "1.0.0"

EXPECTED_CATEGORY_COUNTS: dict[str, int] = {
    "Python Programming": 20,
    "Data Structures": 15,
    "Algorithms": 15,
    "Debugging": 15,
    "SQL": 10,
    "Logical Reasoning": 10,
    "Code Optimization": 10,
    "Software Engineering": 5,
}

DIFFICULTY_LEVELS: list[str] = ["Easy", "Medium", "Hard"]
BENCHMARK_CATEGORIES: list[str] = list(EXPECTED_CATEGORY_COUNTS.keys())


def get_builtin_questions() -> list[dict[str, Any]]:
    """Return all 100 curated benchmark questions as fresh dictionaries."""
    return [dict(q) for q in (QUESTIONS_PART_1 + QUESTIONS_PART_2)]


def validate_dataset(questions: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate dataset uniqueness, required fields, difficulties, and category totals."""
    ids = [q.get("question_id") for q in questions]
    if len(ids) != len(set(ids)):
        dupes = [qid for qid, count in Counter(ids).items() if count > 1]
        raise ValueError(f"Duplicate benchmark question IDs found: {dupes}")

    required_fields = ("question_id", "category", "difficulty", "title", "prompt", "expected_behavior")
    for q in questions:
        for field in required_fields:
            if not q.get(field) or not str(q[field]).strip():
                raise ValueError(f"Question {q.get('question_id')} missing required field '{field}'.")
        if q["difficulty"] not in DIFFICULTY_LEVELS:
            raise ValueError(f"Question {q['question_id']} has invalid difficulty '{q['difficulty']}'.")

    cat_counts = dict(Counter(q["category"] for q in questions))
    diff_counts = dict(Counter(q["difficulty"] for q in questions))
    testable_count = sum(1 for q in questions if q.get("test_spec"))
    return {
        "total": len(questions),
        "testable": testable_count,
        "by_category": cat_counts,
        "by_difficulty": diff_counts,
    }


def seed_benchmark_dataset(db: DatabaseManager) -> dict[str, Any]:
    """Idempotently seed the 100-question benchmark dataset into SQLite."""
    questions = get_builtin_questions()
    stats = validate_dataset(questions)
    db.upsert_benchmark_dataset(
        dataset_id=DATASET_ID,
        name=DATASET_NAME,
        description=DATASET_DESCRIPTION,
        version=DATASET_VERSION,
        questions=questions,
    )
    return stats
