"""Deterministic synthetic market data generator for reproducible testing and benchmarks."""

from __future__ import annotations

import csv
import json
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from src.conventions.calendars import add_months
from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.market_data.models import (
    MarketDataSnapshot,
    MarketQuoteRecord,
    YieldCurvePoint,
)

DEFAULT_VALUATION_TS = datetime(2026, 6, 15, 16, 0, 0, tzinfo=timezone.utc)
DEFAULT_SETTLEMENT_DATE = date(2026, 6, 17)

_DAY_COUNTS = (
    DayCountConvention.ACT_ACT_ICMA,
    DayCountConvention.ACT_ACT_ISDA,
    DayCountConvention.ACT_360,
    DayCountConvention.ACT_365F,
    DayCountConvention.THIRTY_360_US,
    DayCountConvention.THIRTY_E_360,
)
_FREQUENCIES = (
    CouponFrequency.ANNUAL,
    CouponFrequency.SEMIANNUAL,
    CouponFrequency.QUARTERLY,
    CouponFrequency.ZERO,
)
_CURRENCIES = ("USD", "INR", "EUR")
_RATINGS = ("AAA", "AA+", "AA", "A+", "A", "BBB+")
_ISSUERS = (
    "US Treasury Synthetic",
    "GOI Synthetic Sovereign",
    "Yubi Prime Corporate",
    "Euro Bund Synthetic",
    "Apex Infrastructure Finance",
)


def generate_synthetic_snapshot(
    count: int = 25,
    *,
    seed: int = 42,
    valuation_timestamp: Optional[datetime] = None,
    settlement_date: Optional[date] = None,
    snapshot_id: Optional[str] = None,
) -> MarketDataSnapshot:
    """Generate a deterministic, clearly labeled synthetic market data snapshot."""
    rng = random.Random(seed)
    val_ts = valuation_timestamp or DEFAULT_VALUATION_TS
    settle = settlement_date or DEFAULT_SETTLEMENT_DATE

    # Deterministic benchmark yield curves (clearly synthetic)
    curve_defs = [
        ("US_GOVT_SYNTH", "USD", [("0.5", "0.0435"), ("1", "0.0445"), ("2", "0.0455"), ("5", "0.0475"), ("10", "0.0495"), ("30", "0.0520")]),
        ("IN_GSEC_SYNTH", "INR", [("0.5", "0.0660"), ("1", "0.0670"), ("2", "0.0680"), ("5", "0.0695"), ("10", "0.0710"), ("30", "0.0725")]),
        ("EU_BUND_SYNTH", "EUR", [("0.5", "0.0250"), ("1", "0.0260"), ("2", "0.0270"), ("5", "0.0290"), ("10", "0.0315"), ("30", "0.0335")]),
    ]
    curves: list[YieldCurvePoint] = []
    for cname, ccy, pts in curve_defs:
        for tenor, yld in pts:
            curves.append(
                YieldCurvePoint(
                    tenor_years=Decimal(tenor),
                    yield_rate=Decimal(yld),
                    currency=ccy,
                    curve_name=cname,
                    timestamp=val_ts - timedelta(minutes=15),
                )
            )

    benchmarks = {
        "SOFR_SYNTH": Decimal("0.0432"),
        "MIBOR_SYNTH": Decimal("0.0655"),
        "ESTR_SYNTH": Decimal("0.0245"),
    }

    quotes: list[MarketQuoteRecord] = []
    for i in range(count):
        ccy = _CURRENCIES[i % len(_CURRENCIES)]
        freq = _FREQUENCIES[i % len(_FREQUENCIES)]
        dc = _DAY_COUNTS[i % len(_DAY_COUNTS)]
        # ACT/ACT_ICMA is undefined for zero-coupon bonds (freq=0); pair zero-coupon with ACT/365F or ACT/ACT_ISDA
        if freq == CouponFrequency.ZERO and dc == DayCountConvention.ACT_ACT_ICMA:
            dc = DayCountConvention.ACT_365F

        years_back = rng.randint(1, 5)
        years_forward = rng.randint(1, 20)
        issue = add_months(settle, -12 * years_back)
        maturity = add_months(settle, 12 * years_forward)

        base_rf = Decimal("0.046") if ccy == "USD" else (Decimal("0.069") if ccy == "INR" else Decimal("0.029"))
        spread_bps = Decimal(str(rng.choice([0, 25, 55, 90, 140, 210])))
        mkt_yield = (base_rf + spread_bps / Decimal("10000") + Decimal(str(round(rng.uniform(-0.004, 0.008), 4)))).quantize(Decimal("0.0001"))

        coupon_rate = (
            Decimal("0")
            if freq == CouponFrequency.ZERO
            else (mkt_yield + Decimal(str(round(rng.uniform(-0.015, 0.015), 4)))).quantize(Decimal("0.0001"))
        )
        if coupon_rate < Decimal("0.005") and freq != CouponFrequency.ZERO:
            coupon_rate = Decimal("0.0150")

        face_value = Decimal(str(rng.choice([100, 1000, 10000])))
        cal = (
            HolidayCalendarName.US_SIFMA
            if ccy == "USD"
            else (HolidayCalendarName.INDIA_NSE if ccy == "INR" else HolidayCalendarName.TARGET)
        )
        bdc = (
            BusinessDayConvention.MODIFIED_FOLLOWING
            if i % 3 == 0
            else BusinessDayConvention.UNADJUSTED
        )
        comp = CompoundingConvention.CONTINUOUS if i % 11 == 0 else CompoundingConvention.PERIODIC

        quotes.append(
            MarketQuoteRecord(
                bond_id=f"SYNTH-{ccy}-{i+1:05d}",
                currency=ccy,
                face_value=face_value,
                coupon_rate=coupon_rate,
                coupon_frequency=freq,
                issue_date=issue,
                maturity_date=maturity,
                settlement_date=settle,
                day_count=dc,
                market_yield=mkt_yield,
                market_clean_price=None,
                benchmark_rate=base_rf,
                credit_spread_bps=spread_bps,
                timestamp=val_ts - timedelta(minutes=(i % 120)),
                business_day_convention=bdc,
                holiday_calendar=cal,
                compounding=comp,
                redemption_value=face_value,
                issuer=_ISSUERS[i % len(_ISSUERS)],
                rating=_RATINGS[i % len(_RATINGS)],
            )
        )

    return MarketDataSnapshot(
        snapshot_id=snapshot_id or f"synth-seed{seed}-n{count}",
        created_at=val_ts,
        valuation_timestamp=val_ts,
        source="synthetic_generator",
        is_synthetic=True,
        quotes=tuple(quotes),
        yield_curves=tuple(curves),
        benchmark_rates=benchmarks,
    )


def export_snapshot_csv(snapshot: MarketDataSnapshot, path: str | Path) -> Path:
    """Export snapshot quotes to CSV with explicit metadata headers."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "bond_id",
        "currency",
        "face_value",
        "coupon_rate",
        "coupon_frequency",
        "issue_date",
        "maturity_date",
        "settlement_date",
        "day_count",
        "business_day_convention",
        "holiday_calendar",
        "compounding",
        "redemption_value",
        "market_yield",
        "market_clean_price",
        "benchmark_rate",
        "credit_spread_bps",
        "issuer",
        "rating",
        "timestamp",
    ]
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for q in snapshot.quotes:
            writer.writerow(
                {
                    "bond_id": q.bond_id,
                    "currency": q.currency,
                    "face_value": str(q.face_value),
                    "coupon_rate": str(q.coupon_rate),
                    "coupon_frequency": int(q.coupon_frequency),
                    "issue_date": q.issue_date.isoformat(),
                    "maturity_date": q.maturity_date.isoformat(),
                    "settlement_date": q.settlement_date.isoformat(),
                    "day_count": q.day_count.value,
                    "business_day_convention": q.business_day_convention.value,
                    "holiday_calendar": q.holiday_calendar.value,
                    "compounding": q.compounding.value,
                    "redemption_value": str(q.redemption_value or q.face_value),
                    "market_yield": str(q.market_yield) if q.market_yield is not None else "",
                    "market_clean_price": str(q.market_clean_price) if q.market_clean_price is not None else "",
                    "benchmark_rate": str(q.benchmark_rate) if q.benchmark_rate is not None else "",
                    "credit_spread_bps": str(q.credit_spread_bps) if q.credit_spread_bps is not None else "",
                    "issuer": q.issuer or "",
                    "rating": q.rating or "",
                    "timestamp": q.timestamp.isoformat(),
                }
            )
    return out


def export_snapshot_json(snapshot: MarketDataSnapshot, path: str | Path) -> Path:
    """Export full snapshot (quotes, curves, benchmarks, synthetic flag) to JSON."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "snapshot_id": snapshot.snapshot_id,
        "is_synthetic": snapshot.is_synthetic,
        "source": snapshot.source,
        "valuation_timestamp": snapshot.valuation_timestamp.isoformat(),
        "benchmark_rates": {k: str(v) for k, v in snapshot.benchmark_rates.items()},
        "yield_curves": [
            {
                "curve_name": pt.curve_name,
                "currency": pt.currency,
                "tenor_years": str(pt.tenor_years),
                "yield_rate": str(pt.yield_rate),
                "timestamp": pt.timestamp.isoformat(),
            }
            for pt in snapshot.yield_curves
        ],
        "quotes": [
            {
                "bond_id": q.bond_id,
                "currency": q.currency,
                "face_value": str(q.face_value),
                "coupon_rate": str(q.coupon_rate),
                "coupon_frequency": int(q.coupon_frequency),
                "issue_date": q.issue_date.isoformat(),
                "maturity_date": q.maturity_date.isoformat(),
                "settlement_date": q.settlement_date.isoformat(),
                "day_count": q.day_count.value,
                "business_day_convention": q.business_day_convention.value,
                "holiday_calendar": q.holiday_calendar.value,
                "compounding": q.compounding.value,
                "redemption_value": str(q.redemption_value or q.face_value),
                "market_yield": str(q.market_yield) if q.market_yield is not None else None,
                "market_clean_price": str(q.market_clean_price) if q.market_clean_price is not None else None,
                "benchmark_rate": str(q.benchmark_rate) if q.benchmark_rate is not None else None,
                "credit_spread_bps": str(q.credit_spread_bps) if q.credit_spread_bps is not None else None,
                "issuer": q.issuer,
                "rating": q.rating,
                "timestamp": q.timestamp.isoformat(),
            }
            for q in snapshot.quotes
        ],
    }
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out
