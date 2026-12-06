"""Edge-case tests covering leap years, maturity settlement, extreme yields, and invalid inputs."""

from datetime import date
from decimal import Decimal
import pytest

from src.core.enums import (
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.core.exceptions import ConventionError, ValidationError, YTMConvergenceError
from src.core.models import BondTermSheet
from src.pricing.reference import price_bond, solve_ytm


def test_leap_year_and_month_end_maturities() -> None:
    leap_bond = BondTermSheet(
        bond_id="LEAP-2028",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.045"),
        coupon_frequency=CouponFrequency.ANNUAL,
        issue_date=date(2024, 2, 29),
        maturity_date=date(2028, 2, 29),
        settlement_date=date(2026, 2, 28),
        day_count=DayCountConvention.ACT_ACT_ISDA,
        market_yield=Decimal("0.05"),
    )
    res = price_bond(leap_bond)
    assert res.dirty_price == res.clean_price + res.accrued_interest
    assert len(res.cash_flows) == 2


def test_settlement_on_maturity_date() -> None:
    bond = BondTermSheet(
        bond_id="MAT-SETTLE",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=CouponFrequency.SEMIANNUAL,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
        settlement_date=date(2026, 1, 1),
        market_yield=Decimal("0.05"),
    )
    res = price_bond(bond)
    assert res.dirty_price == Decimal("0.000000")
    assert res.clean_price == Decimal("0.000000")
    assert res.accrued_interest == Decimal("0.000000")
    assert res.ytm is None

    with pytest.raises(YTMConvergenceError):
        solve_ytm(bond, clean_price=Decimal("1000"))


def test_negative_zero_and_high_yields() -> None:
    bond = BondTermSheet(
        bond_id="EXTREME-YLD",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.04"),
        coupon_frequency=CouponFrequency.SEMIANNUAL,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2028, 1, 1),
        settlement_date=date(2025, 1, 1),
        day_count=DayCountConvention.ACT_ACT_ICMA,
    )
    p_neg = price_bond(bond, yield_override=Decimal("-0.015"))
    p_zero = price_bond(bond, yield_override=Decimal("0"))
    p_high = price_bond(bond, yield_override=Decimal("0.50"))
    assert p_neg.dirty_price > p_zero.dirty_price > p_high.dirty_price
    # At zero yield, dirty price equals exact sum of undiscounted future cash flows (100 + 3*4 = 112)
    assert p_zero.dirty_price == Decimal("112.000000")


def test_invalid_inputs_rejected_explicitly() -> None:
    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="",
            face_value=Decimal("100"),
            coupon_rate=Decimal("0.05"),
            coupon_frequency=CouponFrequency.ANNUAL,
            issue_date=date(2025, 1, 1),
            maturity_date=date(2028, 1, 1),
            settlement_date=date(2026, 1, 1),
        )

    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="NEG-FACE",
            face_value=Decimal("-100"),
            coupon_rate=Decimal("0.05"),
            coupon_frequency=CouponFrequency.ANNUAL,
            issue_date=date(2025, 1, 1),
            maturity_date=date(2028, 1, 1),
            settlement_date=date(2026, 1, 1),
        )

    with pytest.raises(ValidationError):
        BondTermSheet(
            bond_id="BAD-SETTLE",
            face_value=Decimal("100"),
            coupon_rate=Decimal("0.05"),
            coupon_frequency=CouponFrequency.ANNUAL,
            issue_date=date(2025, 1, 1),
            maturity_date=date(2028, 1, 1),
            settlement_date=date(2029, 1, 1),
        )

    # Zero-coupon bond with ACT/ACT_ICMA must fail explicitly (no silent fallback)
    zcb_icma = BondTermSheet(
        bond_id="ZCB-ICMA",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0"),
        coupon_frequency=CouponFrequency.ZERO,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2028, 1, 1),
        settlement_date=date(2026, 1, 1),
        day_count=DayCountConvention.ACT_ACT_ICMA,
        market_yield=Decimal("0.05"),
    )
    with pytest.raises(ConventionError):
        price_bond(zcb_icma)

    # Unachievable negative target price for YTM
    normal_bond = BondTermSheet(
        bond_id="BAD-YTM",
        face_value=Decimal("100"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=CouponFrequency.ANNUAL,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2028, 1, 1),
        settlement_date=date(2025, 1, 1),
        business_day_convention=BusinessDayConvention.UNADJUSTED,
        holiday_calendar=HolidayCalendarName.NONE,
    )
    with pytest.raises(YTMConvergenceError):
        solve_ytm(normal_bond, dirty_price=Decimal("-10"))
