"""Reusable fixed-income cash-flow schedule generator supporting stubs and amortization."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from src.conventions.calendars import add_months, adjust_business_day, is_end_of_month
from src.conventions.day_count import year_fraction
from src.core.enums import CouponFrequency, DayCountConvention
from src.core.exceptions import ScheduleError
from src.core.models import (
    BondTermSheet,
    CashFlowItem,
    CashFlowSchedule,
    PricingConfig,
)
from src.core.precision import high_precision_context


def _generate_unadjusted_dates(bond: BondTermSheet) -> list[tuple[date, date, date, date]]:
    """Generate (accrual_start, accrual_end, ref_start, ref_end) tuples.

    Supports regular backward generation from maturity, optional first_coupon_date
    (short/long first stub), optional last_coupon_date (short/long last stub),
    end-of-month preservation, and zero-coupon single-period schedules.
    """
    if bond.coupon_frequency == CouponFrequency.ZERO:
        return [(bond.issue_date, bond.maturity_date, bond.issue_date, bond.maturity_date)]

    months_step = 12 // int(bond.coupon_frequency)
    preserve_eom = (
        bond.end_of_month
        if bond.end_of_month is not None
        else (is_end_of_month(bond.maturity_date) or is_end_of_month(bond.issue_date))
    )

    # Case 1: Explicit last_coupon_date creates a final stub [last_coupon_date, maturity_date]
    periods: list[tuple[date, date, date, date]] = []
    anchor_end = bond.maturity_date
    final_stub: Optional[tuple[date, date, date, date]] = None

    if bond.last_coupon_date is not None and bond.last_coupon_date < bond.maturity_date:
        notional_end = add_months(bond.last_coupon_date, months_step, preserve_eom=preserve_eom)
        final_stub = (
            bond.last_coupon_date,
            bond.maturity_date,
            bond.last_coupon_date,
            notional_end,
        )
        anchor_end = bond.last_coupon_date

    # Anchor start of regular chain: first_coupon_date if specified, else issue_date
    chain_floor = bond.first_coupon_date if bond.first_coupon_date is not None else bond.issue_date

    # Walk backward from anchor_end to chain_floor
    regular_dates: list[date] = [anchor_end]
    cur = anchor_end
    step_count = 1
    while cur > chain_floor:
        prev = add_months(anchor_end, -step_count * months_step, preserve_eom=preserve_eom)
        step_count += 1
        if prev <= chain_floor:
            if prev < chain_floor and bond.first_coupon_date is not None:
                # first_coupon_date does not land cleanly on regular backward grid from anchor_end:
                # connect chain_floor directly as start of regular chain
                regular_dates.append(chain_floor)
                break
            regular_dates.append(prev)
            break
        regular_dates.append(prev)
        cur = prev

    regular_dates.reverse()

    # Build period tuples from regular_dates (handling first stub if needed)
    if bond.first_coupon_date is not None:
        first_ref_start = add_months(bond.first_coupon_date, -months_step, preserve_eom=preserve_eom)
        periods.append((bond.issue_date, bond.first_coupon_date, first_ref_start, bond.first_coupon_date))
        for i in range(len(regular_dates) - 1):
            p_start = regular_dates[i]
            p_end = regular_dates[i + 1]
            if p_end > p_start:
                periods.append((p_start, p_end, p_start, p_end))
    else:
        # Check if earliest date overshot issue_date (implicit first stub)
        if regular_dates[0] < bond.issue_date:
            # First period is a short stub [issue_date, regular_dates[1]] with notional ref_start = regular_dates[0]
            if len(regular_dates) < 2:
                raise ScheduleError("Unable to construct valid coupon schedule between issue and maturity.")
            periods.append(
                (bond.issue_date, regular_dates[1], regular_dates[0], regular_dates[1])
            )
            for i in range(1, len(regular_dates) - 1):
                periods.append(
                    (regular_dates[i], regular_dates[i + 1], regular_dates[i], regular_dates[i + 1])
                )
        else:
            for i in range(len(regular_dates) - 1):
                periods.append(
                    (regular_dates[i], regular_dates[i + 1], regular_dates[i], regular_dates[i + 1])
                )

    if final_stub is not None:
        periods.append(final_stub)

    if not periods:
        raise ScheduleError("Generated cash flow schedule is empty.")
    if periods[0][0] != bond.issue_date or periods[-1][1] != bond.maturity_date:
        raise ScheduleError(
            f"Schedule bounds [{periods[0][0]}, {periods[-1][1]}] do not match "
            f"[{bond.issue_date}, {bond.maturity_date}]."
        )
    return periods


def generate_cash_flow_schedule(
    bond: BondTermSheet,
    config: Optional[PricingConfig] = None,
) -> CashFlowSchedule:
    """Generate the full deterministic cash-flow schedule for a BondTermSheet."""
    cfg = config or PricingConfig()
    preserve_eom = (
        bond.end_of_month
        if bond.end_of_month is not None
        else (is_end_of_month(bond.maturity_date) or is_end_of_month(bond.issue_date))
    )

    raw_periods = _generate_unadjusted_dates(bond)

    # Map amortization entries by payment date (adjusted or unadjusted match)
    amort_remaining: dict[date, Decimal] = {}
    for entry in bond.amortization_schedule:
        amort_remaining[entry.payment_date] = amort_remaining.get(entry.payment_date, Decimal("0")) + entry.principal_amount

    redemption_ratio = (
        (bond.redemption_value if bond.redemption_value is not None else bond.face_value)
        / bond.face_value
    )

    with high_precision_context():
        items: list[CashFlowItem] = []
        remaining_principal = bond.face_value
        total_coupons = Decimal("0")
        total_principal = Decimal("0")

        n_periods = len(raw_periods)
        for idx, (u_start, u_end, ref_start, ref_end) in enumerate(raw_periods, start=1):
            pay_date = adjust_business_day(
                u_end,
                bond.business_day_convention,
                bond.effective_payment_calendar,
                bond.custom_holidays,
            )
            if cfg.adjust_accrual_dates:
                acc_start = adjust_business_day(
                    u_start,
                    bond.business_day_convention,
                    bond.holiday_calendar,
                    bond.custom_holidays,
                )
                acc_end = adjust_business_day(
                    u_end,
                    bond.business_day_convention,
                    bond.holiday_calendar,
                    bond.custom_holidays,
                )
            else:
                acc_start, acc_end = u_start, u_end

            if bond.coupon_frequency == CouponFrequency.ZERO:
                if bond.day_count == DayCountConvention.ACT_ACT_ICMA:
                    # Explicitly reject ACT/ACT_ICMA on zero-coupon bonds (no coupon period frequency)
                    year_fraction(
                        acc_start,
                        acc_end,
                        bond.day_count,
                        ref_start=ref_start,
                        ref_end=ref_end,
                        frequency=bond.coupon_frequency,
                        preserve_eom=preserve_eom,
                    )
                yf = year_fraction(acc_start, acc_end, bond.day_count, preserve_eom=preserve_eom)
                coupon_amt = Decimal("0")
            else:
                yf = year_fraction(
                    acc_start,
                    acc_end,
                    bond.day_count,
                    ref_start=ref_start,
                    ref_end=ref_end,
                    frequency=bond.coupon_frequency,
                    preserve_eom=preserve_eom,
                )
                if cfg.fixed_coupon_per_period and acc_start == ref_start and acc_end == ref_end:
                    coupon_amt = remaining_principal * bond.coupon_rate / Decimal(int(bond.coupon_frequency))
                else:
                    coupon_amt = remaining_principal * bond.coupon_rate * yf

            # Determine principal repayment for this period
            if idx == n_periods:
                # Final period redeems remaining principal scaled by redemption_ratio
                # plus any explicit amortization scheduled on maturity.
                scheduled_on_final = amort_remaining.pop(u_end, Decimal("0")) + amort_remaining.pop(pay_date, Decimal("0"))
                if scheduled_on_final > remaining_principal:
                    raise ScheduleError("Final amortization exceeds remaining principal.")
                principal_repay = remaining_principal * redemption_ratio
                next_remaining = Decimal("0")
            else:
                # Match amortization either on unadjusted period end or adjusted payment date,
                # or any amortization date falling inside (u_start, u_end].
                principal_repay = Decimal("0")
                matched_keys = [
                    d for d in amort_remaining if u_start < d <= u_end or d == pay_date
                ]
                for key in matched_keys:
                    principal_repay += amort_remaining.pop(key)
                if principal_repay > remaining_principal:
                    raise ScheduleError(
                        f"Scheduled principal repayment ({principal_repay}) on {pay_date} "
                        f"exceeds remaining principal ({remaining_principal})."
                    )
                next_remaining = remaining_principal - principal_repay

            total_cf = coupon_amt + principal_repay
            items.append(
                CashFlowItem(
                    period_index=idx,
                    accrual_start=acc_start,
                    accrual_end=acc_end,
                    payment_date=pay_date,
                    ref_start=ref_start,
                    ref_end=ref_end,
                    year_fraction=yf,
                    coupon_amount=coupon_amt,
                    principal_repayment=principal_repay,
                    total_cash_flow=total_cf,
                    remaining_principal=next_remaining,
                )
            )
            total_coupons += coupon_amt
            total_principal += principal_repay
            remaining_principal = next_remaining

        if amort_remaining:
            raise ScheduleError(
                f"Unmatched amortization dates outside schedule periods: {sorted(amort_remaining.keys())}"
            )

        return CashFlowSchedule(
            bond_id=bond.bond_id,
            items=tuple(items),
            total_coupons=total_coupons,
            total_principal=total_principal,
            total_cash_flow=total_coupons + total_principal,
        )
