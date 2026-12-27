"""Configurable final benchmark scoring (normalized out of 100) and blind evaluation utilities.

Default Final Benchmark Score weights:
- Automated test pass rate: 40%
- Code quality:             20%
- Correctness:              20%
- Clarity:                  10%
- Efficiency:               10%

IMPORTANT: Missing metrics are kept separate (None) and NEVER silently treated as 0 or 100.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

DEFAULT_FINAL_WEIGHTS: dict[str, float] = {
    "test_pass_rate": 0.40,
    "code_quality": 0.20,
    "correctness": 0.20,
    "clarity": 0.10,
    "efficiency": 0.10,
}


@dataclass
class FinalScoreBreakdown:
    """Normalized final benchmark score with transparent missing-metric tracking."""

    score_100: Optional[float]
    available_weight: float
    components: dict[str, Optional[float]] = field(default_factory=dict)
    missing_metrics: list[str] = field(default_factory=list)
    weights_used: dict[str, float] = field(default_factory=dict)


def normalize_latency_efficiency(
    latency_seconds: Optional[float],
    target_fast_seconds: float = 0.5,
    target_slow_seconds: float = 10.0,
) -> Optional[float]:
    """Map response latency (seconds) to a 0–100 efficiency score linearly on log/bounded scale."""
    if latency_seconds is None or latency_seconds < 0:
        return None
    if latency_seconds <= target_fast_seconds:
        return 100.0
    if latency_seconds >= target_slow_seconds:
        return 0.0
    frac = (latency_seconds - target_fast_seconds) / (target_slow_seconds - target_fast_seconds)
    return round(100.0 * (1.0 - frac), 1)


def compute_final_benchmark_score(
    *,
    test_pass_rate_pct: Optional[float] = None,  # 0–100
    code_quality_100: Optional[float] = None,    # 0–100 (static or normalized 1–10 * 10)
    correctness_10: Optional[float] = None,      # 1–10 (human or judge)
    clarity_10: Optional[float] = None,          # 1–10 (human or judge)
    efficiency_100: Optional[float] = None,      # 0–100
    weights: Optional[Mapping[str, float]] = None,
) -> FinalScoreBreakdown:
    """Compute final normalized benchmark score out of 100 using only available metrics."""
    w = dict(weights or DEFAULT_FINAL_WEIGHTS)
    components: dict[str, Optional[float]] = {
        "test_pass_rate": round(float(test_pass_rate_pct), 2) if test_pass_rate_pct is not None else None,
        "code_quality": round(float(code_quality_100), 2) if code_quality_100 is not None else None,
        "correctness": round(float(correctness_10) * 10.0, 2) if correctness_10 is not None else None,
        "clarity": round(float(clarity_10) * 10.0, 2) if clarity_10 is not None else None,
        "efficiency": round(float(efficiency_100), 2) if efficiency_100 is not None else None,
    }

    weighted_sum = 0.0
    avail_weight = 0.0
    missing: list[str] = []
    for key, weight in w.items():
        val = components.get(key)
        if val is None or weight <= 0:
            missing.append(key)
        else:
            weighted_sum += val * float(weight)
            avail_weight += float(weight)

    if avail_weight <= 0:
        return FinalScoreBreakdown(
            score_100=None,
            available_weight=0.0,
            components=components,
            missing_metrics=missing,
            weights_used=w,
        )

    normalized = round(max(0.0, min(100.0, weighted_sum / avail_weight)), 2)
    return FinalScoreBreakdown(
        score_100=normalized,
        available_weight=round(avail_weight, 4),
        components=components,
        missing_metrics=missing,
        weights_used=w,
    )


def assign_blind_labels(items: list[dict[str, Any]], seed: Optional[int] = None) -> list[dict[str, Any]]:
    """Randomize display order and assign anonymous labels (Response A, B, C...) for blind eval."""
    shuffled = [dict(item) for item in items]
    rng = random.Random(seed)
    rng.shuffle(shuffled)
    for idx, item in enumerate(shuffled):
        label = f"Response {chr(65 + idx)}" if idx < 26 else f"Response #{idx + 1}"
        item["blind_label"] = label
        item["display_order"] = idx + 1
    return shuffled
