"""Optional AI-as-a-Judge evaluation with strict Pydantic JSON validation."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError

from models.base import BaseModelProvider, ModelConfig

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


class JudgeOutputSchema(BaseModel):
    """Strict structured JSON schema validated before saving AI judge evaluations."""

    correctness: float = Field(..., ge=1, le=10)
    completeness: float = Field(..., ge=1, le=10)
    code_quality: float = Field(..., ge=1, le=10)
    logical_consistency: float = Field(..., ge=1, le=10)
    clarity: float = Field(..., ge=1, le=10)
    instruction_adherence: float = Field(..., ge=1, le=10)
    overall_score: float = Field(..., ge=1, le=10)
    reliability_findings: list[str] = Field(default_factory=list)
    explanation: str = Field(..., min_length=5)


JUDGE_SYSTEM_PROMPT = (
    "You are a strict, impartial software engineering evaluator. "
    "You MUST return ONLY a valid JSON object matching the requested schema—no prose before or after. "
    "Do NOT invent or assume test execution results; rely strictly on the provided test summary. "
    "Flag any unsupported claims, missing requirements, incorrect assumptions, fabricated APIs, "
    "or code-explanation contradictions in reliability_findings."
)


def build_judge_prompt(
    question: str,
    response_content: str,
    expected_behavior: str = "",
    test_summary: Optional[str] = None,
    blind_label: str = "Response A",
) -> str:
    """Build a blind evaluation prompt for the AI judge."""
    test_block = (
        f"Automated Test Results (AUTHORITATIVE — do not invent others):\n{test_summary}"
        if test_summary
        else "Automated Test Results: NOT EXECUTED. Do NOT claim or invent test pass/fail results."
    )
    expected_block = expected_behavior or "Evaluate based on correctness, completeness, and best engineering practices."
    return (
        f"Evaluate **{blind_label}** objectively.\n\n"
        f"## Original Task\n{question}\n\n"
        f"## Expected Behavior\n{expected_block}\n\n"
        f"## {test_block}\n\n"
        f"## Candidate Response ({blind_label})\n{response_content}\n\n"
        "Respond with ONLY valid JSON matching this exact schema (scores 1 to 10):\n"
        "{\n"
        '  "correctness": 8,\n'
        '  "completeness": 8,\n'
        '  "code_quality": 7,\n'
        '  "logical_consistency": 8,\n'
        '  "clarity": 9,\n'
        '  "instruction_adherence": 8,\n'
        '  "overall_score": 8.0,\n'
        '  "reliability_findings": ["..."],\n'
        '  "explanation": "Concise evidence-based justification."\n'
        "}"
    )


def parse_and_validate_judge_json(raw_text: str) -> JudgeOutputSchema:
    """Extract JSON from judge output and validate strictly against JudgeOutputSchema."""
    if not raw_text or not raw_text.strip():
        raise ValueError("AI judge returned an empty response.")

    candidate = raw_text.strip()
    block_match = _JSON_BLOCK_RE.search(candidate)
    if block_match:
        candidate = block_match.group(1).strip()
    else:
        # Fallback: locate outer JSON braces
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = candidate[start : end + 1]

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"AI judge output is not valid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("AI judge JSON output must be an object.")

    try:
        return JudgeOutputSchema.model_validate(parsed)
    except ValidationError as exc:
        raise ValueError(f"AI judge JSON failed schema validation: {exc}") from exc


def run_ai_judge(
    provider: BaseModelProvider,
    judge_model: ModelConfig,
    question: str,
    response_content: str,
    expected_behavior: str = "",
    test_summary: Optional[str] = None,
    blind_label: str = "Response A",
) -> tuple[JudgeOutputSchema, dict[str, Any]]:
    """Run AI-as-a-Judge evaluation and return validated schema plus call metadata."""
    if provider.provider_name == "demo":
        raise RuntimeError(
            "AI-as-a-Judge is disabled in Demo Mode to avoid fabricating judge evaluations. "
            "Disable Demo Mode and configure a valid GROQ_API_KEY."
        )

    prompt = build_judge_prompt(
        question=question,
        response_content=response_content,
        expected_behavior=expected_behavior,
        test_summary=test_summary,
        blind_label=blind_label,
    )
    judge_cfg = ModelConfig(
        key=judge_model.key,
        name=judge_model.name,
        model_id=judge_model.model_id,
        provider=judge_model.provider,
        temperature=0.0,
        max_tokens=1024,
        input_price_per_1m=judge_model.input_price_per_1m,
        output_price_per_1m=judge_model.output_price_per_1m,
    )
    resp = provider.generate(prompt=prompt, model_config=judge_cfg, system_prompt=JUDGE_SYSTEM_PROMPT)
    if not resp.is_success or not resp.content:
        raise RuntimeError(f"AI judge call failed: {resp.error_message or 'Unknown error'}")

    validated = parse_and_validate_judge_json(resp.content)
    meta = {
        "judge_model_id": judge_model.model_id,
        "judge_provider": provider.provider_name,
        "latency_seconds": resp.latency_seconds,
        "total_tokens": resp.total_tokens,
        "estimated_cost": resp.estimated_cost,
        "raw_json": validated.model_dump(),
        "test_results_provided": bool(test_summary),
    }
    return validated, meta
