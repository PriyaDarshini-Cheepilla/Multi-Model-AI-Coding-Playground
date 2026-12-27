"""Model registry with SQLite-backed configurable identifiers, toggles, and pricing."""

from __future__ import annotations

from typing import Any, Optional

from config import DEFAULT_MODELS
from database.db import DatabaseManager
from models.base import ModelConfig
from utils.cost_calculator import ModelPricing

SETTINGS_MODELS_KEY = "configured_models"
SETTINGS_DEMO_MODE_KEY = "demo_mode"


class ModelRegistry:
    """Manages configurable models, enabled state, defaults, and pricing metadata."""

    def __init__(
        self,
        db: Optional[DatabaseManager] = None,
        initial_models: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        self.db = db
        self._defaults = [dict(m) for m in (initial_models or DEFAULT_MODELS)]
        self._models: list[ModelConfig] = self._load_models()

    def _load_models(self) -> list[ModelConfig]:
        raw: Optional[list[dict[str, Any]]] = None
        if self.db is not None:
            saved = self.db.get_setting(SETTINGS_MODELS_KEY)
            if isinstance(saved, list) and saved:
                raw = saved
        if raw is None:
            raw = self._defaults
        return [ModelConfig.from_dict(item) for item in raw]

    def save(self) -> None:
        if self.db is not None:
            self.db.set_setting(SETTINGS_MODELS_KEY, [m.to_dict() for m in self._models])

    def list_models(self, enabled_only: bool = False) -> list[ModelConfig]:
        if enabled_only:
            return [m for m in self._models if m.enabled]
        return list(self._models)

    def get_model_by_key(self, key: str) -> Optional[ModelConfig]:
        for model in self._models:
            if model.key == key:
                return model
        return None

    def get_model_by_id(self, model_id: str) -> Optional[ModelConfig]:
        for model in self._models:
            if model.model_id == model_id:
                return model
        return None

    def get_default_models(self) -> list[ModelConfig]:
        return [m for m in self._models if m.enabled and m.is_default]

    def update_model(
        self,
        key: str,
        *,
        name: Optional[str] = None,
        model_id: Optional[str] = None,
        enabled: Optional[bool] = None,
        is_default: Optional[bool] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        input_price_per_1m: Any = ...,
        output_price_per_1m: Any = ...,
        description: Optional[str] = None,
    ) -> ModelConfig:
        model = self.get_model_by_key(key)
        if model is None:
            raise KeyError(f"Model with key '{key}' not found in registry.")
        if name is not None and name.strip():
            model.name = name.strip()
        if model_id is not None:
            if not model_id.strip():
                raise ValueError("Model ID cannot be empty.")
            model.model_id = model_id.strip()
        if enabled is not None:
            model.enabled = bool(enabled)
        if is_default is not None:
            model.is_default = bool(is_default)
        if temperature is not None:
            temp = float(temperature)
            if not (0.0 <= temp <= 2.0):
                raise ValueError("Temperature must be between 0.0 and 2.0.")
            model.temperature = temp
        if max_tokens is not None:
            tokens = int(max_tokens)
            if not (64 <= tokens <= 32768):
                raise ValueError("max_tokens must be between 64 and 32768.")
            model.max_tokens = tokens
        if input_price_per_1m is not ...:
            if input_price_per_1m is not None and float(input_price_per_1m) < 0:
                raise ValueError("Input price cannot be negative.")
            model.input_price_per_1m = (
                float(input_price_per_1m) if input_price_per_1m is not None else None
            )
        if output_price_per_1m is not ...:
            if output_price_per_1m is not None and float(output_price_per_1m) < 0:
                raise ValueError("Output price cannot be negative.")
            model.output_price_per_1m = (
                float(output_price_per_1m) if output_price_per_1m is not None else None
            )
        if description is not None:
            model.description = description.strip()
        self.save()
        return model

    def reset_to_defaults(self) -> list[ModelConfig]:
        self._models = [ModelConfig.from_dict(item) for item in self._defaults]
        self.save()
        return list(self._models)

    def get_pricing_map(self) -> dict[str, ModelPricing]:
        return {
            m.model_id: ModelPricing(
                input_per_1m=m.input_price_per_1m,
                output_per_1m=m.output_price_per_1m,
                source_note=m.pricing_note,
            )
            for m in self._models
        }

    def check_availability(self, available_model_ids: list[str]) -> dict[str, bool]:
        """Return a mapping of configured model_id -> whether it exists in GroqCloud."""
        available_set = set(available_model_ids)
        return {m.model_id: (m.model_id in available_set) for m in self._models}
