"""Application configuration and defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_NAME = "Multi-Model AI Coding & Evaluation Playground"
APP_VERSION = "1.0.0"

TASK_CATEGORIES: list[str] = [
    "Python Programming",
    "Debugging",
    "Data Structures",
    "Algorithms",
    "SQL",
    "Software Development",
    "Code Optimization",
    "Logical Reasoning",
]

EVALUATION_WEIGHTS: dict[str, float] = {
    "correctness": 0.40,
    "code_quality": 0.25,
    "clarity": 0.15,
    "usefulness": 0.20,
}

DEFAULT_SYSTEM_PROMPT = (
    "You are an expert senior software engineer. Provide accurate, clean, "
    "well-structured, production-quality solutions with concise explanations. "
    "Include runnable code inside fenced markdown code blocks when code is requested."
)

# Verified live against GroqCloud /openai/v1/models on 2026-12-27.
# Pricing values are configurable estimates in USD per 1M tokens (from GroqCloud published rates).
DEFAULT_MODELS: list[dict[str, Any]] = [
    {
        "key": "gpt_oss_120b",
        "name": "GPT-OSS 120B",
        "model_id": os.getenv("GROQ_MODEL_GPT_OSS_120B", "openai/gpt-oss-120b").strip(),
        "provider": "groq",
        "description": "OpenAI 120B open-weight MoE model on GroqCloud for complex reasoning and coding.",
        "enabled": True,
        "is_default": True,
        "temperature": 0.2,
        "max_tokens": 2048,
        "input_price_per_1m": 0.33,
        "output_price_per_1m": 0.71,
        "pricing_note": "Configurable estimate (GroqCloud published USD/1M tokens)",
    },
    {
        "key": "gpt_oss_20b",
        "name": "GPT-OSS 20B",
        "model_id": os.getenv("GROQ_MODEL_GPT_OSS_20B", "openai/gpt-oss-20b").strip(),
        "provider": "groq",
        "description": "OpenAI 20B compact MoE model on GroqCloud optimized for speed and cost efficiency.",
        "enabled": True,
        "is_default": True,
        "temperature": 0.2,
        "max_tokens": 2048,
        "input_price_per_1m": 0.17,
        "output_price_per_1m": 0.36,
        "pricing_note": "Configurable estimate (GroqCloud published USD/1M tokens)",
    },
    {
        "key": "qwen_3_8_27b",
        "name": "Qwen 3.8 27B",
        "model_id": os.getenv("GROQ_MODEL_QWEN", "qwen/qwen3.8-27b").strip(),
        "provider": "groq",
        "description": "Qwen 3.8 27B model on GroqCloud (verified available in live model listing).",
        "enabled": True,
        "is_default": True,
        "temperature": 0.2,
        "max_tokens": 2048,
        "input_price_per_1m": 0.80,
        "output_price_per_1m": 4.00,
        "pricing_note": "Configurable estimate (GroqCloud preview USD/1M tokens)",
    },
]


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _parse_int(value: str | None, default: int, min_val: int = 0, max_val: int = 600) -> int:
    if value is None:
        return default
    try:
        parsed = int(value.strip())
        return max(min_val, min(max_val, parsed))
    except ValueError:
        return default


@dataclass
class AppConfig:
    """Runtime application configuration loaded from environment variables."""

    groq_api_key: str = ""
    database_path: Path = field(default_factory=lambda: BASE_DIR / "data" / "playground.db")
    demo_mode: bool = False
    app_env: str = "development"
    request_timeout_seconds: int = 60
    max_retries: int = 2
    docker_image: str = "playground-python-sandbox:latest"
    code_exec_timeout_seconds: int = 5
    code_exec_memory_limit: str = "128m"
    code_exec_cpu_limit: str = "0.5"

    @property
    def has_groq_api_key(self) -> bool:
        return bool(self.groq_api_key and self.groq_api_key.strip() and self.groq_api_key != "your_groq_api_key_here")


def load_config() -> AppConfig:
    """Load configuration from environment and .env file."""
    load_dotenv(BASE_DIR / ".env", override=False)
    raw_db = os.getenv("DATABASE_PATH", "data/playground.db").strip()
    db_path = Path(raw_db)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    return AppConfig(
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        database_path=db_path,
        demo_mode=_parse_bool(os.getenv("DEMO_MODE"), default=False),
        app_env=os.getenv("APP_ENV", "development").strip(),
        request_timeout_seconds=_parse_int(os.getenv("REQUEST_TIMEOUT_SECONDS"), 60, 5, 300),
        max_retries=_parse_int(os.getenv("MAX_RETRIES"), 2, 0, 5),
        docker_image=os.getenv("DOCKER_PYTHON_IMAGE", "playground-python-sandbox:latest").strip(),
        code_exec_timeout_seconds=_parse_int(os.getenv("CODE_EXEC_TIMEOUT_SECONDS"), 5, 1, 30),
    )
