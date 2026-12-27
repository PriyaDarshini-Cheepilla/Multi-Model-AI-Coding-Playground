"""Unit tests for cost calculation utilities."""

from __future__ import annotations

import pytest

from utils.cost_calculator import ModelPricing, calculate_cost_breakdown, estimate_cost


def test_calculate_cost_breakdown_exact_values():
    result = calculate_cost_breakdown(
        input_tokens=1_000,
        output_tokens=2_000,
        input_price_per_1m=0.33,
        output_price_per_1m=0.71,
    )
    assert result is not None
    assert result.is_estimated is True
    assert result.currency == "USD"
    assert result.input_cost == pytest.approx(0.00033, rel=1e-6)
    assert result.output_cost == pytest.approx(0.00142, rel=1e-6)
    assert result.total_cost == pytest.approx(0.00175, rel=1e-6)


def test_calculate_cost_breakdown_zero_tokens():
    result = calculate_cost_breakdown(0, 0, 0.5, 1.0)
    assert result is not None
    assert result.total_cost == 0.0


@pytest.mark.parametrize(
    "inp,out,p_in,p_out",
    [
        (None, 100, 0.5, 1.0),
        (100, None, 0.5, 1.0),
        (100, 100, None, 1.0),
        (100, 100, 0.5, None),
        (None, None, None, None),
    ],
)
def test_calculate_cost_breakdown_returns_none_when_unavailable(inp, out, p_in, p_out):
    assert calculate_cost_breakdown(inp, out, p_in, p_out) is None


def test_calculate_cost_breakdown_rejects_negative_values():
    with pytest.raises(ValueError):
        calculate_cost_breakdown(-1, 100, 0.5, 1.0)
    with pytest.raises(ValueError):
        calculate_cost_breakdown(100, 100, -0.5, 1.0)


def test_estimate_cost_with_pricing_map():
    pricing_map = {
        "openai/gpt-oss-120b": ModelPricing(input_per_1m=0.33, output_per_1m=0.71),
        "unknown/unpriced": ModelPricing(input_per_1m=None, output_per_1m=None),
    }
    cost = estimate_cost("openai/gpt-oss-120b", 500, 1500, pricing_map)
    assert cost == pytest.approx((500 * 0.33 + 1500 * 0.71) / 1_000_000, rel=1e-6)

    assert estimate_cost("unknown/unpriced", 500, 1500, pricing_map) is None
    assert estimate_cost("missing-model", 500, 1500, pricing_map) is None
