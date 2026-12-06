"""Price Elasticity of Demand engine (strictly decoupled from DCF fair valuation)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from src.core.enums import ElasticityClassification, RoundingConvention
from src.core.exceptions import ElasticityError
from src.core.precision import high_precision_context, quantize_output


@dataclass(frozen=True)
class ElasticityParameters:
    """Parameters for constant-elasticity bond investor demand modeling."""

    baseline_price: Decimal
    baseline_quantity: Decimal
    elasticity: Decimal

    def __post_init__(self) -> None:
        if self.baseline_price <= Decimal("0"):
            raise ElasticityError(f"baseline_price must be > 0, got {self.baseline_price}")
        if self.baseline_quantity <= Decimal("0"):
            raise ElasticityError(f"baseline_quantity must be > 0, got {self.baseline_quantity}")
        if self.elasticity < Decimal("0"):
            raise ElasticityError(
                f"Positive elasticity magnitude parameter required (>= 0), got {self.elasticity}"
            )


@dataclass(frozen=True)
class ElasticityScenarioResult:
    """Single price-shock demand scenario result."""

    new_price: Decimal
    price_change_pct: Decimal
    quantity_demanded: Decimal
    quantity_change_pct: Decimal
    implied_arc_elasticity: Decimal
    notional_revenue: Decimal
    revenue_change_pct: Decimal
    classification: ElasticityClassification


def classify_elasticity(epsilon: Decimal) -> ElasticityClassification:
    """Classify demand regime based on positive elasticity magnitude epsilon."""
    if epsilon < Decimal("0"):
        raise ElasticityError("elasticity magnitude cannot be negative.")
    if epsilon == Decimal("0"):
        return ElasticityClassification.PERFECTLY_INELASTIC
    if epsilon < Decimal("1"):
        return ElasticityClassification.INELASTIC
    if epsilon == Decimal("1"):
        return ElasticityClassification.UNIT_ELASTIC
    return ElasticityClassification.ELASTIC


def evaluate_demand_elasticity(
    params: ElasticityParameters,
    new_price: Decimal,
    *,
    decimal_places: int = 6,
) -> ElasticityScenarioResult:
    """Evaluate Q(P) = Q0 * (P / P0)^(-epsilon) and revenue/notional response."""
    if new_price <= Decimal("0"):
        raise ElasticityError(f"new_price must be > 0, got {new_price}")

    with high_precision_context():
        p0 = params.baseline_price
        q0 = params.baseline_quantity
        eps = params.elasticity

        price_ratio = new_price / p0
        # Q(P) = Q0 * (P / P0)^(-epsilon)
        q_new = q0 * (price_ratio ** (-eps))

        pct_dp = (new_price - p0) / p0
        pct_dq = (q_new - q0) / q0

        rev_0 = p0 * q0
        rev_new = new_price * q_new
        pct_drev = (rev_new - rev_0) / rev_0

        # Midpoint arc elasticity for discrete price shocks: (ΔQ / avg_Q) / (ΔP / avg_P)
        if new_price == p0:
            arc_eps = -eps
        else:
            dq_mid = (q_new - q0) / ((q_new + q0) / Decimal("2"))
            dp_mid = (new_price - p0) / ((new_price + p0) / Decimal("2"))
            arc_eps = dq_mid / dp_mid

        return ElasticityScenarioResult(
            new_price=quantize_output(new_price, decimal_places, RoundingConvention.HALF_EVEN),
            price_change_pct=quantize_output(pct_dp * Decimal("100"), 6, RoundingConvention.HALF_EVEN),
            quantity_demanded=quantize_output(q_new, decimal_places, RoundingConvention.HALF_EVEN),
            quantity_change_pct=quantize_output(pct_dq * Decimal("100"), 6, RoundingConvention.HALF_EVEN),
            implied_arc_elasticity=quantize_output(arc_eps, 6, RoundingConvention.HALF_EVEN),
            notional_revenue=quantize_output(rev_new, decimal_places, RoundingConvention.HALF_EVEN),
            revenue_change_pct=quantize_output(pct_drev * Decimal("100"), 6, RoundingConvention.HALF_EVEN),
            classification=classify_elasticity(eps),
        )


def run_price_shock_scenarios(
    params: ElasticityParameters,
    price_shocks_pct: Sequence[Decimal],
    *,
    decimal_places: int = 6,
) -> list[ElasticityScenarioResult]:
    """Run multiple percentage price shock scenarios (e.g., -10, -5, 0, +5, +10)."""
    results: list[ElasticityScenarioResult] = []
    with high_precision_context():
        for shock_pct in price_shocks_pct:
            factor = Decimal("1") + (shock_pct / Decimal("100"))
            if factor <= Decimal("0"):
                raise ElasticityError(f"Price shock {shock_pct}% implies non-positive price.")
            new_p = params.baseline_price * factor
            results.append(evaluate_demand_elasticity(params, new_p, decimal_places=decimal_places))
    return results
