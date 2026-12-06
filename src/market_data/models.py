"""Market data snapshot, yield curve, benchmark rate, and quote models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.core.exceptions import MarketDataError
from src.core.models import BondTermSheet


@dataclass(frozen=True)
class YieldCurvePoint:
    """Single tenor/yield observation on a sovereign or benchmark curve."""

    tenor_years: Decimal
    yield_rate: Decimal
    currency: str
    curve_name: str
    timestamp: datetime

    def __post_init__(self) -> None:
        if self.tenor_years <= Decimal("0"):
            raise MarketDataError(f"tenor_years must be > 0, got {self.tenor_years}")
        if self.yield_rate < Decimal("-0.20") or self.yield_rate > Decimal("2.0"):
            raise MarketDataError(
                f"Yield rate {self.yield_rate} out of valid bounds [-0.20, 2.0]."
            )


@dataclass(frozen=True)
class MarketQuoteRecord:
    """Validated bond market quote and reference observation."""

    bond_id: str
    currency: str
    face_value: Decimal
    coupon_rate: Decimal
    coupon_frequency: CouponFrequency
    issue_date: date
    maturity_date: date
    settlement_date: date
    day_count: DayCountConvention
    market_yield: Optional[Decimal]
    market_clean_price: Optional[Decimal]
    benchmark_rate: Optional[Decimal]
    credit_spread_bps: Optional[Decimal]
    timestamp: datetime
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    holiday_calendar: HolidayCalendarName = HolidayCalendarName.NONE
    compounding: CompoundingConvention = CompoundingConvention.PERIODIC
    redemption_value: Optional[Decimal] = None
    issuer: Optional[str] = None
    rating: Optional[str] = None

    def to_term_sheet(self) -> BondTermSheet:
        """Convert validated quote record to a BondTermSheet."""
        return BondTermSheet(
            bond_id=self.bond_id,
            face_value=self.face_value,
            coupon_rate=self.coupon_rate,
            coupon_frequency=self.coupon_frequency,
            issue_date=self.issue_date,
            maturity_date=self.maturity_date,
            settlement_date=self.settlement_date,
            currency=self.currency,
            market_yield=self.market_yield,
            market_clean_price=self.market_clean_price,
            day_count=self.day_count,
            business_day_convention=self.business_day_convention,
            holiday_calendar=self.holiday_calendar,
            compounding=self.compounding,
            redemption_value=self.redemption_value,
            issuer=self.issuer,
            rating=self.rating,
            credit_spread_bps=self.credit_spread_bps,
        )


@dataclass(frozen=True)
class MarketDataSnapshot:
    """Versioned, validated point-in-time market data snapshot."""

    snapshot_id: str
    created_at: datetime
    valuation_timestamp: datetime
    source: str
    is_synthetic: bool
    quotes: tuple[MarketQuoteRecord, ...]
    yield_curves: tuple[YieldCurvePoint, ...] = field(default_factory=tuple)
    benchmark_rates: dict[str, Decimal] = field(default_factory=dict)

    def get_quote(self, bond_id: str) -> MarketQuoteRecord:
        """Lookup quote by bond_id or raise MarketDataError if missing."""
        for q in self.quotes:
            if q.bond_id == bond_id:
                return q
        raise MarketDataError(f"Missing market data for bond_id={bond_id!r} in snapshot {self.snapshot_id}.")


def validate_snapshot_records(
    quotes: list[MarketQuoteRecord],
    yield_curves: list[YieldCurvePoint],
    *,
    valuation_timestamp: Optional[datetime] = None,
    max_staleness: timedelta = timedelta(days=7),
    min_yield: Decimal = Decimal("-0.20"),
    max_yield: Decimal = Decimal("2.00"),
) -> None:
    """Enforce schema, missing-value, duplicate, staleness, future-leakage, and yield checks."""
    val_ts = valuation_timestamp or datetime.now(timezone.utc)
    if val_ts.tzinfo is None:
        val_ts = val_ts.replace(tzinfo=timezone.utc)

    seen_ids: set[str] = set()
    for q in quotes:
        if q.bond_id in seen_ids:
            raise MarketDataError(f"Duplicate bond record detected: {q.bond_id}")
        seen_ids.add(q.bond_id)

        ts = q.timestamp if q.timestamp.tzinfo is not None else q.timestamp.replace(tzinfo=timezone.utc)
        if ts > val_ts:
            raise MarketDataError(
                f"Future market data leakage detected for {q.bond_id}: "
                f"quote timestamp {ts.isoformat()} > valuation_timestamp {val_ts.isoformat()}."
            )
        if val_ts - ts > max_staleness:
            raise MarketDataError(
                f"Stale market data detected for {q.bond_id}: age {val_ts - ts} exceeds {max_staleness}."
            )

        if q.market_yield is None and q.market_clean_price is None:
            raise MarketDataError(
                f"Missing valuation input for {q.bond_id}: neither market_yield nor market_clean_price provided."
            )
        if q.market_yield is not None:
            if q.market_yield < min_yield or q.market_yield > max_yield:
                raise MarketDataError(
                    f"Invalid yield {q.market_yield} for {q.bond_id}: outside [{min_yield}, {max_yield}]."
                )
        if q.market_clean_price is not None and q.market_clean_price <= Decimal("0"):
            raise MarketDataError(
                f"Invalid market_clean_price {q.market_clean_price} for {q.bond_id}: must be > 0."
            )

    seen_curve_keys: set[tuple[str, str, Decimal]] = set()
    for pt in yield_curves:
        key = (pt.curve_name, pt.currency, pt.tenor_years)
        if key in seen_curve_keys:
            raise MarketDataError(f"Duplicate yield curve point detected: {key}")
        seen_curve_keys.add(key)
        pts = pt.timestamp if pt.timestamp.tzinfo is not None else pt.timestamp.replace(tzinfo=timezone.utc)
        if pts > val_ts:
            raise MarketDataError(
                f"Future yield curve leakage detected for {pt.curve_name} {pt.tenor_years}Y."
            )
        if val_ts - pts > max_staleness:
            raise MarketDataError(
                f"Stale yield curve point detected for {pt.curve_name} {pt.tenor_years}Y."
            )
