"""Market data provider interfaces and CSV/JSON ingestion with strict validation."""

from __future__ import annotations

import csv
import hashlib
import json
from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.core.exceptions import MarketDataError, ValidationError
from src.core.precision import to_decimal
from src.market_data.models import (
    MarketDataSnapshot,
    MarketQuoteRecord,
    YieldCurvePoint,
    validate_snapshot_records,
)

REQUIRED_CSV_COLUMNS = {
    "bond_id",
    "currency",
    "face_value",
    "coupon_rate",
    "coupon_frequency",
    "issue_date",
    "maturity_date",
    "settlement_date",
    "day_count",
    "timestamp",
}


class MarketDataProvider(ABC):
    """Abstract interface for market data providers (CSV, JSON, synthetic, or future external feeds)."""

    @abstractmethod
    def load_snapshot(
        self,
        *,
        valuation_timestamp: Optional[datetime] = None,
        max_staleness: timedelta = timedelta(days=7),
    ) -> MarketDataSnapshot:
        """Load and validate a point-in-time market data snapshot."""


def _parse_iso_date(raw: Any, field_name: str) -> date:
    if raw is None or str(raw).strip() == "":
        raise MarketDataError(f"Missing required date field: {field_name}")
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError as exc:
        raise MarketDataError(f"Invalid ISO date for {field_name}: {raw!r}") from exc


def _parse_iso_datetime(raw: Any, field_name: str) -> datetime:
    if raw is None or str(raw).strip() == "":
        raise MarketDataError(f"Missing required timestamp field: {field_name}")
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise MarketDataError(f"Invalid ISO timestamp for {field_name}: {raw!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _optional_decimal(raw: Any, field_name: str) -> Optional[Decimal]:
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return to_decimal(raw, field_name)
    except ValidationError as exc:
        raise MarketDataError(str(exc)) from exc


def _parse_quote_dict(row: dict[str, Any], idx: int) -> MarketQuoteRecord:
    bond_id = str(row.get("bond_id", "")).strip()
    if not bond_id:
        raise MarketDataError(f"Row {idx}: missing bond_id.")

    currency = str(row.get("currency", "")).strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise MarketDataError(f"Row {idx} ({bond_id}): invalid currency {currency!r}.")

    try:
        face_value = to_decimal(row.get("face_value"), "face_value")
        coupon_rate = to_decimal(row.get("coupon_rate"), "coupon_rate")
    except ValidationError as exc:
        raise MarketDataError(f"Row {idx} ({bond_id}): {exc}") from exc

    try:
        freq_int = int(str(row.get("coupon_frequency", "")).strip())
        coupon_freq = CouponFrequency(freq_int)
    except (ValueError, TypeError) as exc:
        raise MarketDataError(
            f"Row {idx} ({bond_id}): unsupported coupon_frequency {row.get('coupon_frequency')!r}"
        ) from exc

    issue_date = _parse_iso_date(row.get("issue_date"), "issue_date")
    maturity_date = _parse_iso_date(row.get("maturity_date"), "maturity_date")
    settlement_date = _parse_iso_date(row.get("settlement_date"), "settlement_date")
    timestamp = _parse_iso_datetime(row.get("timestamp"), "timestamp")

    try:
        day_count = DayCountConvention(str(row.get("day_count", "")).strip())
    except ValueError as exc:
        raise MarketDataError(
            f"Row {idx} ({bond_id}): unsupported day_count {row.get('day_count')!r}"
        ) from exc

    bdc_raw = str(row.get("business_day_convention") or BusinessDayConvention.UNADJUSTED.value).strip()
    cal_raw = str(row.get("holiday_calendar") or HolidayCalendarName.NONE.value).strip()
    comp_raw = str(row.get("compounding") or CompoundingConvention.PERIODIC.value).strip()

    try:
        bdc = BusinessDayConvention(bdc_raw)
        cal = HolidayCalendarName(cal_raw)
        comp = CompoundingConvention(comp_raw)
    except ValueError as exc:
        raise MarketDataError(f"Row {idx} ({bond_id}): invalid convention: {exc}") from exc

    market_yield = _optional_decimal(row.get("market_yield"), "market_yield")
    market_clean_price = _optional_decimal(row.get("market_clean_price"), "market_clean_price")
    benchmark_rate = _optional_decimal(row.get("benchmark_rate"), "benchmark_rate")
    credit_spread_bps = _optional_decimal(row.get("credit_spread_bps"), "credit_spread_bps")
    redemption_value = _optional_decimal(row.get("redemption_value"), "redemption_value")

    record = MarketQuoteRecord(
        bond_id=bond_id,
        currency=currency,
        face_value=face_value,
        coupon_rate=coupon_rate,
        coupon_frequency=coupon_freq,
        issue_date=issue_date,
        maturity_date=maturity_date,
        settlement_date=settlement_date,
        day_count=day_count,
        market_yield=market_yield,
        market_clean_price=market_clean_price,
        benchmark_rate=benchmark_rate,
        credit_spread_bps=credit_spread_bps,
        timestamp=timestamp,
        business_day_convention=bdc,
        holiday_calendar=cal,
        compounding=comp,
        redemption_value=redemption_value,
        issuer=str(row.get("issuer")).strip() if row.get("issuer") else None,
        rating=str(row.get("rating")).strip() if row.get("rating") else None,
    )
    # Validate underlying term-sheet invariants immediately
    try:
        record.to_term_sheet()
    except ValidationError as exc:
        raise MarketDataError(f"Row {idx} ({bond_id}): {exc}") from exc
    return record


class CSVMarketDataProvider(MarketDataProvider):
    """Load and validate bond market quotes from a CSV file."""

    def __init__(
        self,
        csv_path: str | Path,
        *,
        is_synthetic: bool = False,
        snapshot_id: Optional[str] = None,
    ) -> None:
        self.csv_path = Path(csv_path)
        self.is_synthetic = is_synthetic
        self.snapshot_id = snapshot_id

    def load_snapshot(
        self,
        *,
        valuation_timestamp: Optional[datetime] = None,
        max_staleness: timedelta = timedelta(days=7),
    ) -> MarketDataSnapshot:
        if not self.csv_path.exists():
            raise MarketDataError(f"CSV market data file not found: {self.csv_path}")

        raw_bytes = self.csv_path.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()[:12]

        with self.csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise MarketDataError(f"CSV file {self.csv_path} is empty or missing header.")
            missing_cols = REQUIRED_CSV_COLUMNS - set(reader.fieldnames)
            if missing_cols:
                raise MarketDataError(
                    f"CSV file {self.csv_path} missing required columns: {sorted(missing_cols)}"
                )
            quotes = [_parse_quote_dict(row, idx) for idx, row in enumerate(reader, start=1)]

        if not quotes:
            raise MarketDataError(f"CSV file {self.csv_path} contains zero quote records.")

        val_ts = valuation_timestamp or max(q.timestamp for q in quotes)
        validate_snapshot_records(quotes, [], valuation_timestamp=val_ts, max_staleness=max_staleness)

        snap_id = self.snapshot_id or f"csv-{digest}"
        return MarketDataSnapshot(
            snapshot_id=snap_id,
            created_at=datetime.now(timezone.utc),
            valuation_timestamp=val_ts,
            source=str(self.csv_path),
            is_synthetic=self.is_synthetic,
            quotes=tuple(quotes),
        )


class JSONMarketDataProvider(MarketDataProvider):
    """Load and validate bond quotes, yield curves, and benchmark rates from JSON."""

    def __init__(self, json_path: str | Path) -> None:
        self.json_path = Path(json_path)

    def load_snapshot(
        self,
        *,
        valuation_timestamp: Optional[datetime] = None,
        max_staleness: timedelta = timedelta(days=7),
    ) -> MarketDataSnapshot:
        if not self.json_path.exists():
            raise MarketDataError(f"JSON market data file not found: {self.json_path}")

        raw_text = self.json_path.read_text(encoding="utf-8")
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise MarketDataError(f"Malformed JSON in {self.json_path}: {exc}") from exc

        if not isinstance(payload, dict):
            raise MarketDataError("JSON market snapshot root must be an object.")

        raw_quotes = payload.get("quotes")
        if not isinstance(raw_quotes, list) or not raw_quotes:
            raise MarketDataError("JSON market snapshot must include a non-empty 'quotes' list.")

        quotes = [_parse_quote_dict(row, idx) for idx, row in enumerate(raw_quotes, start=1)]

        curves: list[YieldCurvePoint] = []
        for c_row in payload.get("yield_curves", []):
            curves.append(
                YieldCurvePoint(
                    tenor_years=to_decimal(c_row.get("tenor_years"), "tenor_years"),
                    yield_rate=to_decimal(c_row.get("yield_rate"), "yield_rate"),
                    currency=str(c_row.get("currency", "")).strip().upper(),
                    curve_name=str(c_row.get("curve_name", "")).strip(),
                    timestamp=_parse_iso_datetime(c_row.get("timestamp"), "timestamp"),
                )
            )

        benchmarks: dict[str, Decimal] = {}
        for k, v in payload.get("benchmark_rates", {}).items():
            benchmarks[str(k)] = to_decimal(v, f"benchmark_rates[{k}]")

        val_ts = (
            valuation_timestamp
            or (
                _parse_iso_datetime(payload["valuation_timestamp"], "valuation_timestamp")
                if payload.get("valuation_timestamp")
                else max(q.timestamp for q in quotes)
            )
        )
        validate_snapshot_records(quotes, curves, valuation_timestamp=val_ts, max_staleness=max_staleness)

        digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:12]
        return MarketDataSnapshot(
            snapshot_id=str(payload.get("snapshot_id") or f"json-{digest}"),
            created_at=datetime.now(timezone.utc),
            valuation_timestamp=val_ts,
            source=str(self.json_path),
            is_synthetic=bool(payload.get("is_synthetic", False)),
            quotes=tuple(quotes),
            yield_curves=tuple(curves),
            benchmark_rates=benchmarks,
        )
