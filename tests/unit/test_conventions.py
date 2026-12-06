"""Unit tests for day-count fractions, leap years, business-day rules, and calendars."""

from datetime import date
from decimal import Decimal
import pytest

from src.conventions.calendars import (
    add_months,
    adjust_business_day,
    is_business_day,
    is_leap_year,
)
from src.conventions.day_count import year_fraction
from src.core.enums import (
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.core.exceptions import ConventionError


def test_act_360_and_act_365f_exact() -> None:
    d1 = date(2025, 1, 1)
    d2 = date(2025, 7, 1)  # 181 days
    assert year_fraction(d1, d2, DayCountConvention.ACT_360) == Decimal(181) / Decimal(360)
    assert year_fraction(d1, d2, DayCountConvention.ACT_365F) == Decimal(181) / Decimal(365)


def test_act_act_isda_leap_year_split() -> None:
    # 2024 is leap (366), 2025 is non-leap (365)
    assert is_leap_year(2024)
    assert not is_leap_year(2025)
    d1 = date(2024, 7, 1)
    d2 = date(2025, 7, 1)
    # 2024-07-01 to 2025-01-01 = 184 days in 366-day year
    # 2025-01-01 to 2025-07-01 = 181 days in 365-day year
    expected = Decimal(184) / Decimal(366) + Decimal(181) / Decimal(365)
    assert year_fraction(d1, d2, DayCountConvention.ACT_ACT_ISDA) == expected


def test_act_act_icma_regular_and_missing_context_error() -> None:
    d1 = date(2025, 1, 15)
    d2 = date(2025, 7, 15)
    # Full semiannual period => exactly 0.5
    yf = year_fraction(
        d1,
        d2,
        DayCountConvention.ACT_ACT_ICMA,
        ref_start=d1,
        ref_end=d2,
        frequency=CouponFrequency.SEMIANNUAL,
    )
    assert yf == Decimal("0.5")

    # Missing schedule info must raise ConventionError, never fall back silently
    with pytest.raises(ConventionError):
        year_fraction(d1, d2, DayCountConvention.ACT_ACT_ICMA)

    with pytest.raises(ConventionError):
        year_fraction(
            d1,
            d2,
            DayCountConvention.ACT_ACT_ICMA,
            ref_start=d1,
            ref_end=d2,
            frequency=CouponFrequency.ZERO,
        )


def test_thirty_360_us_and_30e_360_feb_and_31st_rules() -> None:
    # Feb end-of-month in 30/360 US vs 30E/360
    d1 = date(2025, 2, 28)
    d2 = date(2025, 3, 31)
    # 30/360 US: D1=30 (Feb EOM), D2=30 (since D2=31 and D1=30) => (1*30 + 0)/360 = 30/360
    assert year_fraction(d1, d2, DayCountConvention.THIRTY_360_US) == Decimal(30) / Decimal(360)
    # 30E/360: D1=28, D2=30 => (30 + 2)/360 = 32/360
    assert year_fraction(d1, d2, DayCountConvention.THIRTY_E_360) == Decimal(32) / Decimal(360)

    # Regular 6-month 30/360 period = 0.5
    assert year_fraction(date(2025, 1, 31), date(2025, 7, 31), DayCountConvention.THIRTY_360_US) == Decimal("0.5")


def test_month_end_and_leap_day_progression() -> None:
    assert add_months(date(2024, 2, 29), 12, preserve_eom=True) == date(2025, 2, 28)
    assert add_months(date(2025, 2, 28), 12, preserve_eom=True) == date(2026, 2, 28)
    assert add_months(date(2027, 2, 28), 12, preserve_eom=True) == date(2028, 2, 29)


def test_business_day_adjustments_and_calendars() -> None:
    # 2026-07-04 is Saturday -> observed US holiday Friday 2026-07-03
    assert not is_business_day(date(2026, 7, 3), HolidayCalendarName.US_SIFMA)
    assert adjust_business_day(
        date(2026, 7, 3),
        BusinessDayConvention.FOLLOWING,
        HolidayCalendarName.US_SIFMA,
    ) == date(2026, 7, 6)

    # Modified following crosses month-end (2026-10-31 is Saturday -> Nov 2 crosses month -> Oct 30 Fri)
    assert adjust_business_day(
        date(2026, 10, 31),
        BusinessDayConvention.MODIFIED_FOLLOWING,
        HolidayCalendarName.WEEKEND_ONLY,
    ) == date(2026, 10, 30)

    # India NSE Republic Day Jan 26, 2026 (Monday)
    assert not is_business_day(date(2026, 1, 26), HolidayCalendarName.INDIA_NSE)
