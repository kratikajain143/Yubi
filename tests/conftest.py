"""Shared pytest fixtures for the bond pricing engine test suite."""

from datetime import date
from decimal import Decimal
import pytest

from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.core.models import BondTermSheet, PricingConfig


@pytest.fixture
def standard_semiannual_bond() -> BondTermSheet:
    """5-year semiannual 6% bond settling on a coupon date (exact par check ready)."""
    return BondTermSheet(
        bond_id="TEST-SEMI-5Y",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        coupon_frequency=CouponFrequency.SEMIANNUAL,
        issue_date=date(2025, 1, 15),
        maturity_date=date(2030, 1, 15),
        settlement_date=date(2026, 1, 15),
        currency="USD",
        market_yield=Decimal("0.06"),
        day_count=DayCountConvention.ACT_ACT_ICMA,
        business_day_convention=BusinessDayConvention.UNADJUSTED,
        holiday_calendar=HolidayCalendarName.NONE,
        compounding=CompoundingConvention.PERIODIC,
    )


@pytest.fixture
def default_config() -> PricingConfig:
    return PricingConfig()
