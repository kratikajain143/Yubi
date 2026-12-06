"""Runtime invariant checks for schedules, valuations, and demand elasticity."""

from __future__ import annotations

from decimal import Decimal

from src.core.enums import CouponFrequency
from src.core.exceptions import ValidationError
from src.core.models import BondTermSheet, BondValuationResult, CashFlowSchedule
from src.elasticity.demand import ElasticityParameters, ElasticityScenarioResult


def verify_schedule_invariants(bond: BondTermSheet, schedule: CashFlowSchedule) -> None:
    """Verify cash-flow schedule monotonicity, maturity bounds, and principal reconciliation."""
    if not schedule.items:
        raise ValidationError(f"Schedule for {bond.bond_id} cannot be empty.")

    prev_pay = bond.issue_date
    for item in schedule.items:
        if item.accrual_end <= item.accrual_start:
            raise ValidationError(
                f"Period {item.period_index}: accrual_end <= accrual_start."
            )
        if item.payment_date > bond.maturity_date and bond.business_day_convention.value == "UNADJUSTED":
            raise ValidationError(
                f"Period {item.period_index}: payment_date {item.payment_date} exceeds maturity {bond.maturity_date}."
            )
        if item.payment_date < prev_pay:
            raise ValidationError(
                f"Period {item.period_index}: non-monotonic payment_date {item.payment_date} < {prev_pay}."
            )
        prev_pay = item.payment_date
        if item.coupon_amount < Decimal("0") or item.principal_repayment < Decimal("0"):
            raise ValidationError(f"Period {item.period_index}: negative cash flow detected.")
        if item.total_cash_flow != item.coupon_amount + item.principal_repayment:
            raise ValidationError(f"Period {item.period_index}: total_cash_flow mismatch.")

    if bond.coupon_frequency == CouponFrequency.ZERO and schedule.total_coupons != Decimal("0"):
        raise ValidationError("Zero-coupon bond schedule must have zero total coupons.")

    if schedule.items[-1].remaining_principal != Decimal("0"):
        raise ValidationError("Final period remaining_principal must equal 0.")


def verify_valuation_invariants(
    bond: BondTermSheet,
    result: BondValuationResult,
    *,
    tolerance: Decimal = Decimal("1e-5"),
) -> None:
    """Verify Dirty = Clean + Accrued and non-negative risk metrics on standard positive cash flows."""
    reconstructed = result.clean_price + result.accrued_interest
    if abs(result.dirty_price - reconstructed) > tolerance:
        raise ValidationError(
            f"Invariant violation for {bond.bond_id}: dirty ({result.dirty_price}) != "
            f"clean ({result.clean_price}) + accrued ({result.accrued_interest})."
        )
    if result.dirty_price > Decimal("0"):
        if result.macaulay_duration < Decimal("0") or result.modified_duration < Decimal("0"):
            raise ValidationError(f"Negative duration on positive-cash-flow bond {bond.bond_id}.")
        if result.convexity < Decimal("0"):
            raise ValidationError(f"Negative convexity on positive-cash-flow bond {bond.bond_id}.")


def verify_elasticity_invariants(
    params: ElasticityParameters,
    result: ElasticityScenarioResult,
) -> None:
    """Verify demand direction matches inverse price elasticity law."""
    if params.elasticity > Decimal("0"):
        if result.new_price > params.baseline_price and result.quantity_demanded >= params.baseline_quantity:
            raise ValidationError("Law of demand violated: higher price did not reduce quantity.")
        if result.new_price < params.baseline_price and result.quantity_demanded <= params.baseline_quantity:
            raise ValidationError("Law of demand violated: lower price did not increase quantity.")
    elif params.elasticity == Decimal("0"):
        if result.quantity_demanded != params.baseline_quantity:
            raise ValidationError("Zero elasticity must yield constant quantity.")
