"""GroqCloud API provider implementation and concurrent execution utilities."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Optional

from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    Groq,
    NotFoundError,
    RateLimitError,
)

from config import DEFAULT_SYSTEM_PROMPT
from models.base import BaseModelProvider, ModelConfig, ModelResponse
from utils.cost_calculator import calculate_cost_breakdown
from utils.helpers import sanitize_error_message


class GroqProvider(BaseModelProvider):
    """Production provider backed by the official Groq Python SDK."""

    provider_name = "groq"

    def __init__(
        self,
        api_key: Optional[str],
        timeout_seconds: int = 60,
        max_retries: int = 2,
        client_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self.timeout_seconds = max(5, int(timeout_seconds))
        self.max_retries = max(0, int(max_retries))
        self._client_factory = client_factory
        self._client: Optional[Any] = None

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._api_key != "your_groq_api_key_here")

    def _get_client(self) -> Any:
        if not self.is_configured:
            raise ValueError(
                "GROQ_API_KEY is missing or not configured. "
                "Add a valid key to your .env file or enable Demo Mode in Settings."
            )
        if self._client is None:
            if self._client_factory is not None:
                self._client = self._client_factory(
                    api_key=self._api_key,
                    timeout=self.timeout_seconds,
                    max_retries=0,  # Managed explicitly below for clear retry/error handling.
                )
            else:
                self._client = Groq(
                    api_key=self._api_key,
                    timeout=self.timeout_seconds,
                    max_retries=0,
                )
        return self._client

    def _compute_cost(
        self,
        model_config: ModelConfig,
        input_tokens: Optional[int],
        output_tokens: Optional[int],
    ) -> Optional[float]:
        breakdown = calculate_cost_breakdown(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            input_price_per_1m=model_config.input_price_per_1m,
            output_price_per_1m=model_config.output_price_per_1m,
        )
        return breakdown.total_cost if breakdown is not None else None

    def _format_error_response(
        self,
        model_config: ModelConfig,
        latency: float,
        message: str,
    ) -> ModelResponse:
        return ModelResponse(
            provider=self.provider_name,
            model_id=model_config.model_id,
            model_name=model_config.name,
            content=None,
            latency_seconds=round(latency, 4),
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            estimated_cost=None,
            status="error",
            error_message=sanitize_error_message(message, self._api_key),
            is_demo=False,
        )

    def generate(
        self,
        prompt: str,
        model_config: ModelConfig,
        system_prompt: Optional[str] = None,
    ) -> ModelResponse:
        if not prompt or not prompt.strip():
            return self._format_error_response(model_config, 0.0, "Prompt cannot be empty.")

        if not self.is_configured:
            return self._format_error_response(
                model_config,
                0.0,
                "GROQ_API_KEY is not configured. Please set GROQ_API_KEY in .env or switch to Demo Mode.",
            )

        messages = [
            {"role": "system", "content": system_prompt or DEFAULT_SYSTEM_PROMPT},
            {"role": "user", "content": prompt.strip()},
        ]

        start_time = time.perf_counter()
        last_error = "Unknown Groq API failure."

        for attempt in range(self.max_retries + 1):
            try:
                client = self._get_client()
                completion = client.chat.completions.create(
                    model=model_config.model_id,
                    messages=messages,
                    temperature=model_config.temperature,
                    max_tokens=model_config.max_tokens,
                )
                latency = round(time.perf_counter() - start_time, 4)

                choices = getattr(completion, "choices", None)
                if not choices:
                    return self._format_error_response(
                        model_config,
                        latency,
                        f"Model '{model_config.model_id}' returned an empty response with no choices.",
                    )

                first_choice = choices[0]
                message_obj = getattr(first_choice, "message", None)
                content = getattr(message_obj, "content", None) if message_obj else None
                finish_reason = getattr(first_choice, "finish_reason", None)

                if content is None or not str(content).strip():
                    return self._format_error_response(
                        model_config,
                        latency,
                        f"Model '{model_config.model_id}' returned empty text content.",
                    )

                # Extract real usage metadata only when provided by Groq. Never fabricate.
                usage = getattr(completion, "usage", None)
                input_tokens: Optional[int] = None
                output_tokens: Optional[int] = None
                total_tokens: Optional[int] = None
                if usage is not None:
                    raw_in = getattr(usage, "prompt_tokens", None)
                    raw_out = getattr(usage, "completion_tokens", None)
                    raw_total = getattr(usage, "total_tokens", None)
                    if isinstance(raw_in, (int, float)):
                        input_tokens = int(raw_in)
                    if isinstance(raw_out, (int, float)):
                        output_tokens = int(raw_out)
                    if isinstance(raw_total, (int, float)):
                        total_tokens = int(raw_total)
                    elif input_tokens is not None and output_tokens is not None:
                        total_tokens = input_tokens + output_tokens

                estimated_cost = self._compute_cost(model_config, input_tokens, output_tokens)

                return ModelResponse(
                    provider=self.provider_name,
                    model_id=model_config.model_id,
                    model_name=model_config.name,
                    content=str(content),
                    latency_seconds=latency,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    total_tokens=total_tokens,
                    estimated_cost=estimated_cost,
                    status="success",
                    error_message=None,
                    finish_reason=str(finish_reason) if finish_reason is not None else None,
                    is_demo=False,
                )

            except AuthenticationError:
                latency = time.perf_counter() - start_time
                return self._format_error_response(
                    model_config,
                    latency,
                    "Authentication failed: invalid GROQ_API_KEY. Verify your key in .env.",
                )
            except NotFoundError as exc:
                latency = time.perf_counter() - start_time
                return self._format_error_response(
                    model_config,
                    latency,
                    f"Model '{model_config.model_id}' is unavailable or not found on GroqCloud. "
                    f"Update the model identifier in Settings. ({exc})",
                )
            except BadRequestError as exc:
                latency = time.perf_counter() - start_time
                msg = str(exc)
                if "decommissioned" in msg.lower() or "model" in msg.lower() and "not found" in msg.lower():
                    msg = (
                        f"Model '{model_config.model_id}' appears deprecated or unavailable on GroqCloud. "
                        f"Please select a supported model ID in Settings. Details: {msg}"
                    )
                else:
                    msg = f"Invalid request for model '{model_config.model_id}': {msg}"
                return self._format_error_response(model_config, latency, msg)
            except RateLimitError as exc:
                last_error = f"Rate limit reached for '{model_config.model_id}'. Please retry shortly. ({exc})"
                if attempt < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
            except APITimeoutError:
                last_error = (
                    f"Request timed out after {self.timeout_seconds}s for '{model_config.model_id}'."
                )
                if attempt < self.max_retries:
                    time.sleep(1.0 * (2**attempt))
                    continue
            except APIConnectionError as exc:
                last_error = f"Network connection error while reaching GroqCloud: {exc}"
                if attempt < self.max_retries:
                    time.sleep(1.0 * (2**attempt))
                    continue
            except APIStatusError as exc:
                status_code = getattr(exc, "status_code", None)
                last_error = f"Groq API error (HTTP {status_code}) for '{model_config.model_id}': {exc}"
                if status_code is not None and 500 <= int(status_code) < 600 and attempt < self.max_retries:
                    time.sleep(1.0 * (2**attempt))
                    continue
                break
            except Exception as exc:
                last_error = f"Unexpected error calling '{model_config.model_id}': {exc}"
                break

        return self._format_error_response(model_config, time.perf_counter() - start_time, last_error)

    def list_available_models(self) -> list[str]:
        """Query GroqCloud for currently accessible model identifiers."""
        if not self.is_configured:
            return []
        client = self._get_client()
        response = client.models.list()
        data = getattr(response, "data", None) or []
        return sorted(str(m.id) for m in data if getattr(m, "id", None))

    def check_connection(self) -> dict[str, Any]:
        """Test connectivity and authentication against GroqCloud."""
        if not self.is_configured:
            return {
                "connected": False,
                "status": "not_configured",
                "message": "GROQ_API_KEY is not set in environment or .env.",
                "available_models": [],
            }
        try:
            start = time.perf_counter()
            models = self.list_available_models()
            elapsed = round(time.perf_counter() - start, 3)
            return {
                "connected": True,
                "status": "connected",
                "message": f"Connected to GroqCloud ({len(models)} models accessible, {elapsed:.2f}s).",
                "latency_seconds": elapsed,
                "available_models": models,
            }
        except AuthenticationError:
            return {
                "connected": False,
                "status": "invalid_key",
                "message": "Invalid GROQ_API_KEY. Authentication rejected by GroqCloud.",
                "available_models": [],
            }
        except APITimeoutError:
            return {
                "connected": False,
                "status": "timeout",
                "message": f"Connection to GroqCloud timed out after {self.timeout_seconds}s.",
                "available_models": [],
            }
        except APIConnectionError as exc:
            return {
                "connected": False,
                "status": "network_error",
                "message": sanitize_error_message(f"Network error connecting to GroqCloud: {exc}", self._api_key),
                "available_models": [],
            }
        except Exception as exc:
            return {
                "connected": False,
                "status": "error",
                "message": sanitize_error_message(f"Groq connection check failed: {exc}", self._api_key),
                "available_models": [],
            }


class DemoModelProvider(BaseModelProvider):
    """Clearly labelled mock provider strictly for offline Demo/Test Mode."""

    provider_name = "demo"

    def generate(
        self,
        prompt: str,
        model_config: ModelConfig,
        system_prompt: Optional[str] = None,
    ) -> ModelResponse:
        start = time.perf_counter()
        delay_map = {
            "gpt_oss_120b": 0.35,
            "gpt_oss_20b": 0.18,
            "qwen_3_8_27b": 0.28,
        }
        time.sleep(delay_map.get(model_config.key, 0.22))
        latency = round(time.perf_counter() - start, 4)

        sample_content = (
            f"> **[DEMO MODE — MOCK RESPONSE]** No live GroqCloud API call was made for `{model_config.model_id}`.\n\n"
            f"### Simulated Approach ({model_config.name})\n\n"
            f"Prompt received ({len(prompt.strip())} chars). Below is a placeholder Python example "
            "demonstrating the side-by-side comparison UI:\n\n"
            "```python\n"
            "def solve_demo(items):\n"
            "    \"\"\"Placeholder demo implementation.\"\"\"\n"
            "    return sorted(items)\n"
            "```\n\n"
            "- Switch off **Demo Mode** in Settings to receive real GroqCloud model responses."
        )
        # Never fabricate API token counts or billing costs in demo mode.
        return ModelResponse(
            provider=self.provider_name,
            model_id=model_config.model_id,
            model_name=f"{model_config.name} [DEMO]",
            content=sample_content,
            latency_seconds=latency,
            input_tokens=None,
            output_tokens=None,
            total_tokens=None,
            estimated_cost=None,
            status="success",
            error_message=None,
            finish_reason="demo_stop",
            is_demo=True,
        )

    def check_connection(self) -> dict[str, Any]:
        return {
            "connected": True,
            "status": "demo",
            "message": "Demo Mode is active. Responses are simulated locally and not sent to GroqCloud.",
            "available_models": [],
        }

    def list_available_models(self) -> list[str]:
        return []


def run_models_concurrently(
    provider: BaseModelProvider,
    prompt: str,
    model_configs: list[ModelConfig],
    system_prompt: Optional[str] = None,
    max_workers: Optional[int] = None,
) -> list[ModelResponse]:
    """Execute the same prompt across multiple models concurrently via ThreadPoolExecutor.

    Each model request is isolated so failures never interrupt other models.
    Results are returned in the same order as `model_configs`.
    """
    if not model_configs:
        return []

    worker_count = max_workers or len(model_configs)
    worker_count = max(1, min(worker_count, 10))
    results_by_index: dict[int, ModelResponse] = {}

    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        future_to_index = {
            executor.submit(provider.generate, prompt, cfg, system_prompt): idx
            for idx, cfg in enumerate(model_configs)
        }
        for future in as_completed(future_to_index):
            idx = future_to_index[future]
            cfg = model_configs[idx]
            try:
                results_by_index[idx] = future.result()
            except Exception as exc:
                results_by_index[idx] = ModelResponse(
                    provider=provider.provider_name,
                    model_id=cfg.model_id,
                    model_name=cfg.name,
                    content=None,
                    latency_seconds=None,
                    status="error",
                    error_message=sanitize_error_message(f"Unhandled execution error: {exc}"),
                    is_demo=provider.provider_name == "demo",
                )

    return [results_by_index[i] for i in range(len(model_configs))]
