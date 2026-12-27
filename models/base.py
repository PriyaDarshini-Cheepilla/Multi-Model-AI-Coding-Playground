"""Abstract provider interface and shared data models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ModelConfig:
    """Configuration for a single AI model entry."""

    key: str
    name: str
    model_id: str
    provider: str = "groq"
    description: str = ""
    enabled: bool = True
    is_default: bool = True
    temperature: float = 0.2
    max_tokens: int = 2048
    input_price_per_1m: Optional[float] = None
    output_price_per_1m: Optional[float] = None
    pricing_note: str = "Configurable estimate"

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "model_id": self.model_id,
            "provider": self.provider,
            "description": self.description,
            "enabled": self.enabled,
            "is_default": self.is_default,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "input_price_per_1m": self.input_price_per_1m,
            "output_price_per_1m": self.output_price_per_1m,
            "pricing_note": self.pricing_note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelConfig":
        return cls(
            key=str(data["key"]),
            name=str(data["name"]),
            model_id=str(data["model_id"]).strip(),
            provider=str(data.get("provider", "groq")),
            description=str(data.get("description", "")),
            enabled=bool(data.get("enabled", True)),
            is_default=bool(data.get("is_default", True)),
            temperature=float(data.get("temperature", 0.2)),
            max_tokens=int(data.get("max_tokens", 2048)),
            input_price_per_1m=(
                float(data["input_price_per_1m"])
                if data.get("input_price_per_1m") is not None
                else None
            ),
            output_price_per_1m=(
                float(data["output_price_per_1m"])
                if data.get("output_price_per_1m") is not None
                else None
            ),
            pricing_note=str(data.get("pricing_note", "Configurable estimate")),
        )


@dataclass
class ModelResponse:
    """Standardized response payload returned by any model provider."""

    provider: str
    model_id: str
    model_name: str
    content: Optional[str] = None
    latency_seconds: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    estimated_cost: Optional[float] = None
    status: str = "success"  # 'success' | 'error'
    error_message: Optional[str] = None
    finish_reason: Optional[str] = None
    is_demo: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_success(self) -> bool:
        return self.status == "success" and bool(self.content)


class BaseModelProvider(ABC):
    """Abstract base class for AI model providers."""

    provider_name: str = "base"

    @abstractmethod
    def generate(
        self,
        prompt: str,
        model_config: ModelConfig,
        system_prompt: Optional[str] = None,
    ) -> ModelResponse:
        """Execute a prompt against the specified model and return a ModelResponse."""

    @abstractmethod
    def check_connection(self) -> dict[str, Any]:
        """Verify provider connectivity and return status metadata."""

    @abstractmethod
    def list_available_models(self) -> list[str]:
        """Return currently available model identifiers from the provider."""
