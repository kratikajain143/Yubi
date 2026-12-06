"""Core immutable domain models for bonds, schedules, pricing results, and conventions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
    RoundingConvention,
    StubType,
)
from src.core.exceptions import ValidationError


@dataclass(frozen=True)
class AmortizationEntry:
    """Single principal amortization event before or at maturity."""

    payment_date: date
    principal_amount: Decimal

    def __post_init__(self) -> None:
        if self.principal_amount <= Decimal("0"):
            raise ValidationError(
                f"Amortization principal_amount must be > 0, got {self.principal_amount}"
            )


@dataclass(frozen=True)
class PricingConfig:
    """Explicit configuration for rounding, compounding, and numerical tolerances."""

    currency_decimals: int = 6
    rounding_mode: RoundingConvention = RoundingConvention.HALF_EVEN
    zero_coupon_compounding_frequency: int = 2
    fixed_coupon_per_period: bool = False
    adjust_accrual_dates: bool = False
    ytm_tolerance: Decimal = Decimal("1e-11")
    dv01_bump_bps: Decimal = Decimal("1")

    def __post_init__(self) -> None:
        if not (0 <= self.currency_decimals <= 12):
            raise ValidationError("currency_decimals must be between 0 and 12.")
        if self.zero_coupon_compounding_frequency not in (1, 2, 4, 12):
            raise ValidationError("zero_coupon_compounding_frequency must be 1, 2, 4, or 12.")
        if self.ytm_tolerance <= Decimal("0"):
            raise ValidationError("ytm_tolerance must be strictly positive.")
        if self.dv01_bump_bps <= Decimal("0"):
            raise ValidationError("dv01_bump_bps must be strictly positive.")


@dataclass(frozen=True)
class BondTermSheet:
    """Full contractual specification of a fixed-income bond."""

    bond_id: str
    face_value: Decimal
    coupon_rate: Decimal
    coupon_frequency: CouponFrequency
    issue_date: date
    maturity_date: date
    settlement_date: date
    currency: str = "USD"
    market_yield: Optional[Decimal] = None
    market_clean_price: Optional[Decimal] = None
    day_count: DayCountConvention = DayCountConvention.ACT_ACT_ICMA
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    holiday_calendar: HolidayCalendarName = HolidayCalendarName.NONE
    payment_calendar: Optional[HolidayCalendarName] = None
    custom_holidays: tuple[date, ...] = ()
    compounding: CompoundingConvention = CompoundingConvention.PERIODIC
    redemption_value: Optional[Decimal] = None
    first_coupon_date: Optional[date] = None
    last_coupon_date: Optional[date] = None
    end_of_month: Optional[bool] = None
    stub_type: StubType = StubType.NONE
    amortization_schedule: tuple[AmortizationEntry, ...] = ()
    is_callable: bool = False
    call_date: Optional[date] = None
    call_price: Optional[Decimal] = None
    is_puttable: bool = False
    put_date: Optional[date] = None
    put_price: Optional[Decimal] = None
    rating: Optional[str] = None
    issuer: Optional[str] = None
    credit_spread_bps: Optional[Decimal] = None

    def __post_init__(self) -> None:
        if not self.bond_id or not self.bond_id.strip():
            raise ValidationError("bond_id must be a non-empty string.")
        if self.face_value <= Decimal("0"):
            raise ValidationError(f"face_value must be > 0, got {self.face_value}")
        if self.coupon_rate < Decimal("0"):
            raise ValidationError(f"coupon_rate cannot be negative, got {self.coupon_rate}")
        if self.issue_date >= self.maturity_date:
            raise ValidationError(
                f"issue_date ({self.issue_date}) must be strictly before maturity_date ({self.maturity_date})."
            )
        if self.settlement_date < self.issue_date or self.settlement_date > self.maturity_date:
            raise ValidationError(
                f"settlement_date ({self.settlement_date}) must fall within "
                f"[{self.issue_date}, {self.maturity_date}]."
            )
        if len(self.currency.strip()) != 3 or not self.currency.isalpha():
            raise ValidationError(f"currency must be a 3-letter ISO code, got {self.currency!r}")

        redemption = self.redemption_value if self.redemption_value is not None else self.face_value
        if redemption <= Decimal("0"):
            raise ValidationError(f"redemption_value must be > 0, got {redemption}")
        object.__setattr__(self, "redemption_value", redemption)

        if self.first_coupon_date is not None:
            if not (self.issue_date < self.first_coupon_date <= self.maturity_date):
                raise ValidationError(
                    "first_coupon_date must be strictly after issue_date and <= maturity_date."
                )
        if self.last_coupon_date is not None:
            if not (self.issue_date <= self.last_coupon_date < self.maturity_date):
                raise ValidationError(
                    "last_coupon_date must be >= issue_date and strictly before maturity_date."
                )
        if (
            self.first_coupon_date is not None
            and self.last_coupon_date is not None
            and self.first_coupon_date > self.last_coupon_date
        ):
            raise ValidationError("first_coupon_date cannot be after last_coupon_date.")

        if self.coupon_frequency == CouponFrequency.ZERO and self.coupon_rate > Decimal("0"):
            raise ValidationError("Zero-coupon bonds must have coupon_rate == 0.")

        if self.amortization_schedule:
            total_amort = sum(entry.principal_amount for entry in self.amortization_schedule)
            if total_amort > self.face_value:
                raise ValidationError(
                    f"Total scheduled amortization ({total_amort}) exceeds face_value ({self.face_value})."
                )
            seen_dates: set[date] = set()
            for entry in self.amortization_schedule:
                if not (self.issue_date < entry.payment_date <= self.maturity_date):
                    raise ValidationError(
                        f"Amortization date {entry.payment_date} must lie in (issue_date, maturity_date]."
                    )
                if entry.payment_date in seen_dates:
                    raise ValidationError(f"Duplicate amortization date: {entry.payment_date}")
                seen_dates.add(entry.payment_date)

        if self.is_callable and self.call_date is not None:
            if not (self.issue_date < self.call_date <= self.maturity_date):
                raise ValidationError("call_date must lie in (issue_date, maturity_date].")
            if self.call_price is not None and self.call_price <= Decimal("0"):
                raise ValidationError("call_price must be > 0.")

        if self.is_puttable and self.put_date is not None:
            if not (self.issue_date < self.put_date <= self.maturity_date):
                raise ValidationError("put_date must lie in (issue_date, maturity_date].")
            if self.put_price is not None and self.put_price <= Decimal("0"):
                raise ValidationError("put_price must be > 0.")

        if self.market_yield is not None and not self.market_yield.is_finite():
            raise ValidationError("market_yield must be finite.")
        if self.market_clean_price is not None and self.market_clean_price <= Decimal("0"):
            raise ValidationError("market_clean_price must be > 0.")

    @property
    def effective_payment_calendar(self) -> HolidayCalendarName:
        """Return payment calendar, falling back to primary holiday calendar."""
        return self.payment_calendar or self.holiday_calendar


@dataclass(frozen=True)
class CashFlowItem:
    """Single contractual or projected cash flow entry."""

    period_index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    ref_start: date
    ref_end: date
    year_fraction: Decimal
    coupon_amount: Decimal
    principal_repayment: Decimal
    total_cash_flow: Decimal
    remaining_principal: Decimal
    discount_time: Optional[Decimal] = None
    discount_factor: Optional[Decimal] = None
    present_value: Optional[Decimal] = None


@dataclass(frozen=True)
class CashFlowSchedule:
    """Complete generated cash-flow schedule for a bond."""

    bond_id: str
    items: tuple[CashFlowItem, ...]
    total_coupons: Decimal
    total_principal: Decimal
    total_cash_flow: Decimal


@dataclass(frozen=True)
class BondValuationResult:
    """Deterministic output of the high-precision DCF pricing engine."""

    bond_id: str
    currency: str
    settlement_date: date
    yield_used: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    clean_price: Decimal
    ytm: Optional[Decimal]
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    cash_flows: tuple[CashFlowItem, ...] = field(default_factory=tuple)
    ytm_residual: Optional[Decimal] = None
