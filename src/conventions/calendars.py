"""Deterministic holiday calendars, date arithmetic, and business-day adjustment rules."""

from __future__ import annotations

import calendar as std_calendar
from datetime import date, timedelta
from functools import lru_cache
from typing import Iterable

from src.core.enums import BusinessDayConvention, HolidayCalendarName
from src.core.exceptions import ConventionError


_MONTH_DAYS = (0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def is_leap_year(year: int) -> bool:
    """Return True if year is a Gregorian leap year."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_month(year: int, month: int) -> int:
    """Return exact number of calendar days in (year, month)."""
    if month == 2 and is_leap_year(year):
        return 29
    return _MONTH_DAYS[month]


def is_end_of_month(d: date) -> bool:
    """Return True if date d is the last calendar day of its month."""
    return d.day == days_in_month(d.year, d.month)


def add_months(d: date, months: int, preserve_eom: bool = False) -> date:
    """Add (or subtract) integer months from date d, clamping or preserving month-end."""
    total_months = (d.year * 12 + (d.month - 1)) + months
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    max_day = days_in_month(target_year, target_month)
    if preserve_eom and is_end_of_month(d):
        target_day = max_day
    else:
        target_day = min(d.day, max_day)
    return date(target_year, target_month, target_day)


def _easter_sunday(year: int) -> date:
    """Compute Gregorian Easter Sunday using Meeus/Jones/Butcher algorithm."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """Return the n-th occurrence (1-indexed) of weekday (0=Mon..6=Sun) in (year, month)."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    """Return the last occurrence of weekday (0=Mon..6=Sun) in (year, month)."""
    last = date(year, month, days_in_month(year, month))
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def _us_observed(d: date) -> date:
    """Shift Saturday holidays to Friday and Sunday holidays to Monday."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=256)
def _year_holidays(calendar_name: HolidayCalendarName, year: int) -> frozenset[date]:
    """Return deterministic set of non-weekend holidays for a given calendar and year."""
    if calendar_name in (HolidayCalendarName.NONE, HolidayCalendarName.WEEKEND_ONLY):
        return frozenset()

    if calendar_name == HolidayCalendarName.US_SIFMA:
        holidays = {
            _us_observed(date(year, 1, 1)),      # New Year's Day
            _nth_weekday(year, 1, 0, 3),         # MLK Jr. Day (3rd Mon Jan)
            _nth_weekday(year, 2, 0, 3),         # Presidents' Day (3rd Mon Feb)
            _easter_sunday(year) - timedelta(days=2),  # Good Friday
            _last_weekday(year, 5, 0),           # Memorial Day (Last Mon May)
            _us_observed(date(year, 7, 4)),      # Independence Day
            _nth_weekday(year, 9, 0, 1),         # Labor Day (1st Mon Sep)
            _nth_weekday(year, 10, 0, 2),        # Columbus Day (2nd Mon Oct)
            _us_observed(date(year, 11, 11)),    # Veterans Day
            _nth_weekday(year, 11, 3, 4),        # Thanksgiving (4th Thu Nov)
            _us_observed(date(year, 12, 25)),    # Christmas Day
        }
        if year >= 2021:
            holidays.add(_us_observed(date(year, 6, 19)))  # Juneteenth
        return frozenset(holidays)

    if calendar_name == HolidayCalendarName.TARGET:
        easter = _easter_sunday(year)
        return frozenset(
            {
                date(year, 1, 1),
                easter - timedelta(days=2),  # Good Friday
                easter + timedelta(days=1),  # Easter Monday
                date(year, 5, 1),
                date(year, 12, 25),
                date(year, 12, 26),
            }
        )

    if calendar_name == HolidayCalendarName.INDIA_NSE:
        # Fixed national holidays; variable lunar holidays can be supplied via custom_holidays.
        return frozenset(
            {
                date(year, 1, 26),   # Republic Day
                date(year, 5, 1),    # Maharashtra Day
                date(year, 8, 15),   # Independence Day
                date(year, 10, 2),   # Gandhi Jayanti
                date(year, 12, 25),  # Christmas
            }
        )

    raise ConventionError(f"Unsupported holiday calendar: {calendar_name}")


def is_business_day(
    d: date,
    calendar_name: HolidayCalendarName = HolidayCalendarName.NONE,
    custom_holidays: Iterable[date] = (),
) -> bool:
    """Return True if d is a valid business day under the selected calendar."""
    custom_set = frozenset(custom_holidays)
    if calendar_name == HolidayCalendarName.NONE:
        return d not in custom_set
    if d.weekday() >= 5:
        return False
    if d in custom_set:
        return False
    return d not in _year_holidays(calendar_name, d.year)


def adjust_business_day(
    d: date,
    convention: BusinessDayConvention,
    calendar_name: HolidayCalendarName = HolidayCalendarName.NONE,
    custom_holidays: Iterable[date] = (),
) -> date:
    """Adjust date d according to the configured BusinessDayConvention and holiday calendar."""
    if convention == BusinessDayConvention.UNADJUSTED:
        return d

    custom_tuple = tuple(custom_holidays)
    if is_business_day(d, calendar_name, custom_tuple):
        return d

    if convention == BusinessDayConvention.FOLLOWING:
        cur = d
        while not is_business_day(cur, calendar_name, custom_tuple):
            cur += timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.PRECEDING:
        cur = d
        while not is_business_day(cur, calendar_name, custom_tuple):
            cur -= timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.MODIFIED_FOLLOWING:
        cur = d
        while not is_business_day(cur, calendar_name, custom_tuple):
            cur += timedelta(days=1)
        if cur.month != d.month:
            cur = d
            while not is_business_day(cur, calendar_name, custom_tuple):
                cur -= timedelta(days=1)
        return cur

    raise ConventionError(f"Unsupported business day convention: {convention}")
