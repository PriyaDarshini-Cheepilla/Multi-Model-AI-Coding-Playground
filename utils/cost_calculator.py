"""Token-based API cost estimation utilities.

Pricing values are strictly configurable and never fabricated.
If token usage or model pricing is unavailable, functions return None so the UI displays 'N/A'.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Optional


@dataclass(frozen=True)
class ModelPricing:
    """Pricing rates per 1,000,000 tokens in USD."""

    input_per_1m: Optional[float] = None
    output_per_1m: Optional[float] = None
    currency: str = "USD"
    source_note: str = "Configurable estimate"

    @property
    def is_configured(self) -> bool:
        """Return True if both input and output rates are defined."""
        return (
            self.input_per_1m is not None
            and self.output_per_1m is not None
            and self.input_per_1m >= 0
            and self.output_per_1m >= 0
        )


@dataclass(frozen=True)
class CostBreakdown:
    """Calculated estimated cost breakdown for a single model response."""

    input_cost: float
    output_cost: float
    total_cost: float
    currency: str = "USD"
    is_estimated: bool = True


def calculate_cost_breakdown(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    input_price_per_1m: Optional[float],
    output_price_per_1m: Optional[float],
    currency: str = "USD",
) -> Optional[CostBreakdown]:
    """Calculate estimated cost from actual token counts and configured per-1M pricing.

    Returns None when any required input is unavailable or negative.
    """
    if input_tokens is None or output_tokens is None:
        return None
    if input_price_per_1m is None or output_price_per_1m is None:
        return None
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("Token counts cannot be negative.")
    if input_price_per_1m < 0 or output_price_per_1m < 0:
        raise ValueError("Pricing rates cannot be negative.")

    input_cost = (input_tokens / 1_000_000.0) * float(input_price_per_1m)
    output_cost = (output_tokens / 1_000_000.0) * float(output_price_per_1m)
    total_cost = input_cost + output_cost
    return CostBreakdown(
        input_cost=round(input_cost, 10),
        output_cost=round(output_cost, 10),
        total_cost=round(total_cost, 10),
        currency=currency,
        is_estimated=True,
    )


def estimate_cost(
    model_id: str,
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    pricing_map: Mapping[str, ModelPricing],
) -> Optional[float]:
    """Estimate total USD cost for a model response using a pricing map."""
    pricing = pricing_map.get(model_id)
    if pricing is None or not pricing.is_configured:
        return None
    breakdown = calculate_cost_breakdown(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        input_price_per_1m=pricing.input_per_1m,
        output_price_per_1m=pricing.output_per_1m,
        currency=pricing.currency,
    )
    return breakdown.total_cost if breakdown is not None else None
