"""Explicit high-precision day-count fraction implementations."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from src.core.enums import CouponFrequency, DayCountConvention
from src.core.exceptions import ConventionError
from src.core.precision import high_precision_context
from src.conventions.calendars import add_months, days_in_month, is_leap_year


def _is_last_day_of_feb(d: date) -> bool:
    return d.month == 2 and d.day == days_in_month(d.year, 2)


def year_fraction(
    start_date: date,
    end_date: date,
    convention: DayCountConvention,
    *,
    ref_start: Optional[date] = None,
    ref_end: Optional[date] = None,
    frequency: Optional[CouponFrequency | int] = None,
    preserve_eom: bool = True,
) -> Decimal:
    """Compute the exact Decimal year fraction between start_date and end_date.

    Raises ConventionError if end_date < start_date or if ACT/ACT_ICMA lacks
    the required schedule context (ref_start, ref_end, positive frequency).
    """
    if end_date < start_date:
        raise ConventionError(
            f"end_date ({end_date}) cannot precede start_date ({start_date})."
        )
    if end_date == start_date:
        return Decimal("0")

    with high_precision_context():
        if convention == DayCountConvention.ACT_360:
            return Decimal((end_date - start_date).days) / Decimal(360)

        if convention == DayCountConvention.ACT_365F:
            return Decimal((end_date - start_date).days) / Decimal(365)

        if convention == DayCountConvention.ACT_ACT_ISDA:
            if start_date.year == end_date.year:
                denom = Decimal(366 if is_leap_year(start_date.year) else 365)
                return Decimal((end_date - start_date).days) / denom

            total = Decimal("0")
            first_year_end = date(start_date.year + 1, 1, 1)
            denom_start = Decimal(366 if is_leap_year(start_date.year) else 365)
            total += Decimal((first_year_end - start_date).days) / denom_start

            # Full intermediate years each contribute 1.0 exactly
            full_years = end_date.year - start_date.year - 1
            if full_years > 0:
                total += Decimal(full_years)

            last_year_start = date(end_date.year, 1, 1)
            denom_end = Decimal(366 if is_leap_year(end_date.year) else 365)
            total += Decimal((end_date - last_year_start).days) / denom_end
            return total

        if convention == DayCountConvention.THIRTY_360_US:
            y1, m1, d1 = start_date.year, start_date.month, start_date.day
            y2, m2, d2 = end_date.year, end_date.month, end_date.day

            if _is_last_day_of_feb(start_date):
                if _is_last_day_of_feb(end_date):
                    d2 = 30
                d1 = 30
            if d2 == 31 and d1 in (30, 31):
                d2 = 30
            if d1 == 31:
                d1 = 30

            numerator = (y2 - y1) * 360 + (m2 - m1) * 30 + (d2 - d1)
            return Decimal(numerator) / Decimal(360)

        if convention == DayCountConvention.THIRTY_E_360:
            y1, m1, d1 = start_date.year, start_date.month, start_date.day
            y2, m2, d2 = end_date.year, end_date.month, end_date.day

            if d1 == 31:
                d1 = 30
            if d2 == 31:
                d2 = 30

            numerator = (y2 - y1) * 360 + (m2 - m1) * 30 + (d2 - d1)
            return Decimal(numerator) / Decimal(360)

        if convention == DayCountConvention.ACT_ACT_ICMA:
            freq_val = int(frequency) if frequency is not None else 0
            if freq_val <= 0 or ref_start is None or ref_end is None:
                raise ConventionError(
                    "ACT/ACT_ICMA requires explicit ref_start, ref_end, and positive frequency."
                )
            if ref_end <= ref_start:
                raise ConventionError(
                    f"ACT/ACT_ICMA ref_end ({ref_end}) must be after ref_start ({ref_start})."
                )
            return _icma_year_fraction(
                start_date=start_date,
                end_date=end_date,
                ref_start=ref_start,
                ref_end=ref_end,
                freq=freq_val,
                preserve_eom=preserve_eom,
            )

    raise ConventionError(f"Unsupported day-count convention: {convention}")


def _icma_year_fraction(
    start_date: date,
    end_date: date,
    ref_start: date,
    ref_end: date,
    freq: int,
    preserve_eom: bool,
) -> Decimal:
    """Compute ACT/ACT ICMA year fraction, handling regular and multi-period/stub spans."""
    months_per_period = 12 // freq
    # Fast path when [start_date, end_date] lies completely inside the reference period
    if start_date >= ref_start and end_date <= ref_end:
        denom_days = (ref_end - ref_start).days
        return Decimal((end_date - start_date).days) / (Decimal(freq) * Decimal(denom_days))

    # Subdivide into notional regular periods anchored backward from ref_end
    # when spanning beyond [ref_start, ref_end] (e.g., long stub or discounting across periods).
    total = Decimal("0")
    cur_end = ref_end
    if end_date > ref_end:
        # Step forward from ref_end until covering end_date
        cur_start = ref_start
        cur_period_end = ref_end
        while cur_period_end < end_date:
            next_start = cur_period_end
            next_end = add_months(cur_period_end, months_per_period, preserve_eom=preserve_eom)
            if next_end <= next_start:
                raise ConventionError("Invalid ICMA notional period progression.")
            cur_period_end = next_end
        # Walk backward from cur_period_end to cover [start_date, end_date]
        cur_end = cur_period_end

    # Walk backward across notional periods covering [start_date, end_date]
    guard = 0
    while cur_end > start_date:
        guard += 1
        if guard > 2400:
            raise ConventionError("ICMA period iteration limit exceeded.")
        # Use supplied [ref_start, ref_end] if cur_end matches ref_end and ref_start is regular-length,
        # otherwise step notional months_per_period backward.
        if cur_end == ref_end and add_months(ref_end, -months_per_period, preserve_eom=preserve_eom) == ref_start:
            cur_start = ref_start
        else:
            cur_start = add_months(cur_end, -months_per_period, preserve_eom=preserve_eom)

        seg_start = max(start_date, cur_start)
        seg_end = min(end_date, cur_end)
        if seg_end > seg_start:
            period_days = (cur_end - cur_start).days
            total += Decimal((seg_end - seg_start).days) / (Decimal(freq) * Decimal(period_days))
        cur_end = cur_start

    return total
