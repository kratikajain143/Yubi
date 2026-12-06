"""High-throughput vectorized NumPy batch pricing engine with per-record error isolation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import math
import time
from typing import Any, Literal, Optional, Sequence

import numpy as np

from src.cashflows.schedule import _generate_unadjusted_dates
from src.conventions.calendars import (
    add_months,
    adjust_business_day,
    days_in_month,
    is_end_of_month,
    is_leap_year,
)
from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    HolidayCalendarName,
)
from src.core.exceptions import BondEngineError, ConventionError, ValidationError
from src.core.models import AmortizationEntry, BondTermSheet, PricingConfig
from src.core.precision import to_decimal
from src.pricing.reference import price_bond, solve_ytm


@dataclass(frozen=True)
class BatchItemResult:
    """Deterministic per-record result from batch valuation."""

    index: int
    bond_id: str
    status: Literal["ok", "error"]
    currency: Optional[str] = None
    dirty_price: Optional[float] = None
    accrued_interest: Optional[float] = None
    clean_price: Optional[float] = None
    yield_used: Optional[float] = None
    macaulay_duration: Optional[float] = None
    modified_duration: Optional[float] = None
    convexity: Optional[float] = None
    dv01: Optional[float] = None
    num_cash_flows: int = 0
    error: Optional[str] = None


@dataclass(frozen=True)
class BatchExecutionReport:
    """Aggregate batch pricing output and timing telemetry."""

    engine_mode: str
    total_records: int
    succeeded: int
    failed: int
    elapsed_ms: float
    throughput_bonds_per_sec: float
    per_bond_latency_us: float
    results: tuple[BatchItemResult, ...]


def _is_last_feb_day(d: date) -> bool:
    return d.month == 2 and d.day == days_in_month(d.year, 2)


def _year_fraction_float(
    start_date: date,
    end_date: date,
    convention: DayCountConvention,
    *,
    ref_start: Optional[date] = None,
    ref_end: Optional[date] = None,
    freq: int = 0,
    preserve_eom: bool = True,
) -> float:
    """Exact float64 mirror of src.conventions.day_count.year_fraction."""
    if end_date < start_date:
        raise ConventionError(f"end_date ({end_date}) precedes start_date ({start_date}).")
    if end_date == start_date:
        return 0.0

    if convention == DayCountConvention.ACT_360:
        return (end_date - start_date).days / 360.0

    if convention == DayCountConvention.ACT_365F:
        return (end_date - start_date).days / 365.0

    if convention == DayCountConvention.ACT_ACT_ISDA:
        if start_date.year == end_date.year:
            return (end_date - start_date).days / (366.0 if is_leap_year(start_date.year) else 365.0)
        total = (date(start_date.year + 1, 1, 1) - start_date).days / (
            366.0 if is_leap_year(start_date.year) else 365.0
        )
        full_years = end_date.year - start_date.year - 1
        if full_years > 0:
            total += float(full_years)
        total += (end_date - date(end_date.year, 1, 1)).days / (
            366.0 if is_leap_year(end_date.year) else 365.0
        )
        return total

    if convention == DayCountConvention.THIRTY_360_US:
        y1, m1, d1 = start_date.year, start_date.month, start_date.day
        y2, m2, d2 = end_date.year, end_date.month, end_date.day
        if _is_last_feb_day(start_date):
            if _is_last_feb_day(end_date):
                d2 = 30
            d1 = 30
        if d2 == 31 and d1 in (30, 31):
            d2 = 30
        if d1 == 31:
            d1 = 30
        return ((y2 - y1) * 360 + (m2 - m1) * 30 + (d2 - d1)) / 360.0

    if convention == DayCountConvention.THIRTY_E_360:
        y1, m1, d1 = start_date.year, start_date.month, start_date.day
        y2, m2, d2 = end_date.year, end_date.month, end_date.day
        if d1 == 31:
            d1 = 30
        if d2 == 31:
            d2 = 30
        return ((y2 - y1) * 360 + (m2 - m1) * 30 + (d2 - d1)) / 360.0

    if convention == DayCountConvention.ACT_ACT_ICMA:
        if freq <= 0 or ref_start is None or ref_end is None or ref_end <= ref_start:
            raise ConventionError("ACT/ACT_ICMA requires ref_start, ref_end, and positive frequency.")
        if start_date >= ref_start and end_date <= ref_end:
            return (end_date - start_date).days / (freq * (ref_end - ref_start).days)

        months_per_period = 12 // freq
        cur_end = ref_end
        if end_date > ref_end:
            while cur_end < end_date:
                cur_end = add_months(cur_end, months_per_period, preserve_eom=preserve_eom)

        total = 0.0
        guard = 0
        while cur_end > start_date:
            guard += 1
            if guard > 2400:
                raise ConventionError("ICMA period iteration limit exceeded.")
            if cur_end == ref_end and add_months(ref_end, -months_per_period, preserve_eom=preserve_eom) == ref_start:
                cur_start = ref_start
            else:
                cur_start = add_months(cur_end, -months_per_period, preserve_eom=preserve_eom)
            seg_start = max(start_date, cur_start)
            seg_end = min(end_date, cur_end)
            if seg_end > seg_start:
                total += (seg_end - seg_start).days / (freq * (cur_end - cur_start).days)
            cur_end = cur_start
        return total

    raise ConventionError(f"Unsupported day-count convention: {convention}")


def coerce_term_sheet(raw: BondTermSheet | dict[str, Any]) -> BondTermSheet:
    """Convert a dictionary record into a validated BondTermSheet."""
    if isinstance(raw, BondTermSheet):
        return raw

    def _d(val: Any, name: str) -> Decimal:
        return to_decimal(val, name)

    def _dt(val: Any, name: str) -> date:
        if isinstance(val, date):
            return val
        if not val:
            raise ValidationError(f"Missing date for {name}.")
        try:
            return date.fromisoformat(str(val).strip())
        except ValueError as exc:
            raise ValidationError(f"Invalid ISO date for {name}: {val!r}") from exc

    amort_raw = raw.get("amortization_schedule") or ()
    amort_entries = tuple(
        AmortizationEntry(
            payment_date=_dt(a["payment_date"], "amortization.payment_date"),
            principal_amount=_d(a["principal_amount"], "amortization.principal_amount"),
        )
        for a in amort_raw
    )

    try:
        freq = CouponFrequency(int(raw["coupon_frequency"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise ValidationError(f"Invalid coupon_frequency: {raw.get('coupon_frequency')!r}") from exc

    try:
        dc = DayCountConvention(str(raw.get("day_count", DayCountConvention.ACT_ACT_ICMA.value)))
        bdc = BusinessDayConvention(str(raw.get("business_day_convention", BusinessDayConvention.UNADJUSTED.value)))
        cal = HolidayCalendarName(str(raw.get("holiday_calendar", HolidayCalendarName.NONE.value)))
        pay_cal = (
            HolidayCalendarName(str(raw["payment_calendar"]))
            if raw.get("payment_calendar")
            else None
        )
        comp = CompoundingConvention(str(raw.get("compounding", CompoundingConvention.PERIODIC.value)))
    except ValueError as exc:
        raise ValidationError(f"Invalid financial convention: {exc}") from exc

    return BondTermSheet(
        bond_id=str(raw.get("bond_id", "")),
        face_value=_d(raw.get("face_value"), "face_value"),
        coupon_rate=_d(raw.get("coupon_rate"), "coupon_rate"),
        coupon_frequency=freq,
        issue_date=_dt(raw.get("issue_date"), "issue_date"),
        maturity_date=_dt(raw.get("maturity_date"), "maturity_date"),
        settlement_date=_dt(raw.get("settlement_date"), "settlement_date"),
        currency=str(raw.get("currency", "USD")).upper(),
        market_yield=_d(raw["market_yield"], "market_yield") if raw.get("market_yield") not in (None, "") else None,
        market_clean_price=_d(raw["market_clean_price"], "market_clean_price")
        if raw.get("market_clean_price") not in (None, "")
        else None,
        day_count=dc,
        business_day_convention=bdc,
        holiday_calendar=cal,
        payment_calendar=pay_cal,
        compounding=comp,
        redemption_value=_d(raw["redemption_value"], "redemption_value")
        if raw.get("redemption_value") not in (None, "")
        else None,
        first_coupon_date=_dt(raw["first_coupon_date"], "first_coupon_date")
        if raw.get("first_coupon_date") not in (None, "")
        else None,
        last_coupon_date=_dt(raw["last_coupon_date"], "last_coupon_date")
        if raw.get("last_coupon_date") not in (None, "")
        else None,
        end_of_month=raw.get("end_of_month"),
        amortization_schedule=amort_entries,
        issuer=raw.get("issuer"),
        rating=raw.get("rating"),
        credit_spread_bps=_d(raw["credit_spread_bps"], "credit_spread_bps")
        if raw.get("credit_spread_bps") not in (None, "")
        else None,
    )


@dataclass
class _ExtractedBondFlows:
    index: int
    bond_id: str
    currency: str
    yield_val: float
    comp_freq: float
    is_continuous: bool
    accrued: float
    cash_flows: list[float]
    times: list[float]


def _extract_fast_flows(index: int, bond: BondTermSheet, cfg: PricingConfig) -> _ExtractedBondFlows:
    """Extract float64 cash flows, times, and accrued interest mirroring reference logic."""
    preserve_eom = (
        bond.end_of_month
        if bond.end_of_month is not None
        else (is_end_of_month(bond.maturity_date) or is_end_of_month(bond.issue_date))
    )
    raw_periods = _generate_unadjusted_dates(bond)

    amort_remaining: dict[date, float] = {}
    for entry in bond.amortization_schedule:
        amort_remaining[entry.payment_date] = amort_remaining.get(entry.payment_date, 0.0) + float(entry.principal_amount)

    face = float(bond.face_value)
    redemption_ratio = float(bond.redemption_value or bond.face_value) / face
    coupon_rate = float(bond.coupon_rate)
    freq_int = int(bond.coupon_frequency)
    remaining_principal = face
    n_periods = len(raw_periods)

    accrued = 0.0
    future_cfs: list[float] = []
    future_ts: list[float] = []
    prev_icma_date: Optional[date] = None
    prev_icma_t: float = 0.0

    for p_idx, (u_start, u_end, ref_start, ref_end) in enumerate(raw_periods, start=1):
        pay_date = adjust_business_day(
            u_end,
            bond.business_day_convention,
            bond.effective_payment_calendar,
            bond.custom_holidays,
        )
        if cfg.adjust_accrual_dates:
            acc_start = adjust_business_day(u_start, bond.business_day_convention, bond.holiday_calendar, bond.custom_holidays)
            acc_end = adjust_business_day(u_end, bond.business_day_convention, bond.holiday_calendar, bond.custom_holidays)
        else:
            acc_start, acc_end = u_start, u_end

        if bond.coupon_frequency == CouponFrequency.ZERO:
            if bond.day_count == DayCountConvention.ACT_ACT_ICMA:
                raise ConventionError("ACT/ACT_ICMA is undefined for zero-coupon bonds.")
            coupon_amt = 0.0
        else:
            yf = _year_fraction_float(
                acc_start,
                acc_end,
                bond.day_count,
                ref_start=ref_start,
                ref_end=ref_end,
                freq=freq_int,
                preserve_eom=preserve_eom,
            )
            if cfg.fixed_coupon_per_period and acc_start == ref_start and acc_end == ref_end:
                coupon_amt = remaining_principal * coupon_rate / freq_int
            else:
                coupon_amt = remaining_principal * coupon_rate * yf

        if p_idx == n_periods:
            amort_remaining.pop(u_end, None)
            amort_remaining.pop(pay_date, None)
            principal_repay = remaining_principal * redemption_ratio
            next_remaining = 0.0
        else:
            principal_repay = 0.0
            matched = [d for d in amort_remaining if u_start < d <= u_end or d == pay_date]
            for k in matched:
                principal_repay += amort_remaining.pop(k)
            next_remaining = remaining_principal - principal_repay

        # Accrued interest check: active period satisfies acc_start <= settlement < acc_end
        if (
            bond.coupon_frequency != CouponFrequency.ZERO
            and bond.settlement_date < bond.maturity_date
            and acc_start <= bond.settlement_date < acc_end
        ):
            if bond.settlement_date > acc_start:
                acc_yf = _year_fraction_float(
                    acc_start,
                    bond.settlement_date,
                    bond.day_count,
                    ref_start=ref_start,
                    ref_end=ref_end,
                    freq=freq_int,
                    preserve_eom=preserve_eom,
                )
                accrued = remaining_principal * coupon_rate * acc_yf
        elif (
            bond.coupon_frequency != CouponFrequency.ZERO
            and bond.settlement_date < bond.maturity_date
            and acc_end <= bond.settlement_date < pay_date
            and accrued == 0.0
        ):
            acc_yf = _year_fraction_float(
                acc_start,
                acc_end,
                bond.day_count,
                ref_start=ref_start,
                ref_end=ref_end,
                freq=freq_int,
                preserve_eom=preserve_eom,
            )
            accrued = remaining_principal * coupon_rate * acc_yf

        if pay_date > bond.settlement_date:
            if bond.day_count == DayCountConvention.ACT_ACT_ICMA:
                if prev_icma_date is not None and pay_date >= prev_icma_date and pay_date == ref_end and prev_icma_date == ref_start:
                    # Regular consecutive ICMA period adds exactly 1 / freq without re-walking from settlement
                    t = prev_icma_t + (1.0 / freq_int)
                elif prev_icma_date is not None and pay_date >= prev_icma_date:
                    t = prev_icma_t + _year_fraction_float(
                        prev_icma_date,
                        pay_date,
                        DayCountConvention.ACT_ACT_ICMA,
                        ref_start=ref_start,
                        ref_end=ref_end,
                        freq=freq_int,
                        preserve_eom=preserve_eom,
                    )
                else:
                    t = _year_fraction_float(
                        bond.settlement_date,
                        pay_date,
                        DayCountConvention.ACT_ACT_ICMA,
                        ref_start=ref_start,
                        ref_end=ref_end,
                        freq=freq_int,
                        preserve_eom=preserve_eom,
                    )
                prev_icma_date = pay_date
                prev_icma_t = t
            else:
                t = _year_fraction_float(
                    bond.settlement_date,
                    pay_date,
                    bond.day_count,
                    preserve_eom=preserve_eom,
                )
            future_cfs.append(coupon_amt + principal_repay)
            future_ts.append(t)

        remaining_principal = next_remaining

    if bond.market_yield is not None:
        y_val = float(bond.market_yield)
    elif bond.market_clean_price is not None and future_cfs:
        solved_y, _ = solve_ytm(bond, clean_price=bond.market_clean_price, config=cfg)
        y_val = float(solved_y)
    elif not future_cfs:
        y_val = 0.0
    else:
        raise ValidationError(f"Bond {bond.bond_id} missing both market_yield and market_clean_price.")

    is_cont = bond.compounding == CompoundingConvention.CONTINUOUS
    if bond.compounding == CompoundingConvention.ANNUAL:
        comp_freq = 1.0
    elif bond.coupon_frequency == CouponFrequency.ZERO:
        comp_freq = float(cfg.zero_coupon_compounding_frequency)
    else:
        comp_freq = float(freq_int)

    if not is_cont and (1.0 + y_val / comp_freq) <= 0.0:
        raise ValidationError(f"Yield ({y_val}) implies non-positive compounding base.")

    return _ExtractedBondFlows(
        index=index,
        bond_id=bond.bond_id,
        currency=bond.currency,
        yield_val=y_val,
        comp_freq=comp_freq,
        is_continuous=is_cont,
        accrued=accrued,
        cash_flows=future_cfs,
        times=future_ts,
    )


def price_batch_reference(
    records: Sequence[BondTermSheet | dict[str, Any]],
    *,
    config: Optional[PricingConfig] = None,
) -> BatchExecutionReport:
    """Reference single-bond Decimal loop with isolated error handling."""
    cfg = config or PricingConfig()
    results: list[BatchItemResult] = []
    t0 = time.perf_counter()

    for idx, raw in enumerate(records):
        bid = raw.bond_id if isinstance(raw, BondTermSheet) else str(raw.get("bond_id", f"row-{idx}"))
        try:
            bond = coerce_term_sheet(raw)
            res = price_bond(bond, config=cfg, include_cash_flows=False)
            results.append(
                BatchItemResult(
                    index=idx,
                    bond_id=bond.bond_id,
                    status="ok",
                    currency=res.currency,
                    dirty_price=float(res.dirty_price),
                    accrued_interest=float(res.accrued_interest),
                    clean_price=float(res.clean_price),
                    yield_used=float(res.yield_used),
                    macaulay_duration=float(res.macaulay_duration),
                    modified_duration=float(res.modified_duration),
                    convexity=float(res.convexity),
                    dv01=float(res.dv01),
                    num_cash_flows=len(res.cash_flows),
                )
            )
        except BondEngineError as exc:
            results.append(BatchItemResult(index=idx, bond_id=bid, status="error", error=str(exc)))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    succeeded = sum(1 for r in results if r.status == "ok")
    n = len(records)
    throughput = (n / (elapsed_ms / 1000.0)) if elapsed_ms > 0 else 0.0
    per_bond_us = (elapsed_ms * 1000.0 / n) if n > 0 else 0.0
    return BatchExecutionReport(
        engine_mode="reference_decimal",
        total_records=n,
        succeeded=succeeded,
        failed=n - succeeded,
        elapsed_ms=elapsed_ms,
        throughput_bonds_per_sec=throughput,
        per_bond_latency_us=per_bond_us,
        results=tuple(results),
    )


def price_batch_scalar_loop(
    records: Sequence[BondTermSheet | dict[str, Any]],
    *,
    config: Optional[PricingConfig] = None,
) -> BatchExecutionReport:
    """Fast float64 schedule + scalar Python loop (intermediate baseline before vectorization)."""
    cfg = config or PricingConfig()
    results: list[BatchItemResult] = []
    bump = float(cfg.dv01_bump_bps) / 10000.0
    t0 = time.perf_counter()

    for idx, raw in enumerate(records):
        bid = raw.bond_id if isinstance(raw, BondTermSheet) else str(raw.get("bond_id", f"row-{idx}"))
        try:
            bond = coerce_term_sheet(raw)
            ext = _extract_fast_flows(idx, bond, cfg)
            if not ext.cash_flows:
                results.append(
                    BatchItemResult(
                        index=idx,
                        bond_id=bond.bond_id,
                        status="ok",
                        currency=ext.currency,
                        dirty_price=0.0,
                        accrued_interest=0.0,
                        clean_price=0.0,
                        yield_used=ext.yield_val,
                        macaulay_duration=0.0,
                        modified_duration=0.0,
                        convexity=0.0,
                        dv01=0.0,
                        num_cash_flows=0,
                    )
                )
                continue

            y = ext.yield_val
            m = ext.comp_freq
            dirty = 0.0
            dp = 0.0
            d2p = 0.0
            dirty_dn = 0.0
            dirty_up = 0.0
            if ext.is_continuous:
                for cf, t in zip(ext.cash_flows, ext.times):
                    pv = cf * math.exp(-y * t)
                    dirty += pv
                    dp += -t * pv
                    d2p += (t * t) * pv
                    dirty_dn += cf * math.exp(-(y - bump) * t)
                    dirty_up += cf * math.exp(-(y + bump) * t)
                mac_dur = (-dp / dirty) if dirty > 0 else 0.0
                mod_dur = mac_dur
            else:
                r1 = 1.0 + y / m
                r_dn = 1.0 + (y - bump) / m
                r_up = 1.0 + (y + bump) / m
                inv_m = 1.0 / m
                for cf, t in zip(ext.cash_flows, ext.times):
                    pv = cf * (r1 ** (-m * t))
                    dirty += pv
                    dp += -(t / r1) * pv
                    d2p += (t * (t + inv_m) / (r1 * r1)) * pv
                    if r_dn > 0:
                        dirty_dn += cf * (r_dn ** (-m * t))
                    dirty_up += cf * (r_up ** (-m * t))
                mod_dur = (-dp / dirty) if dirty > 0 else 0.0
                mac_dur = mod_dur * r1

            conv = (d2p / dirty) if dirty > 0 else 0.0
            dv01 = (dirty_dn - dirty_up) / (2.0 * float(cfg.dv01_bump_bps)) if (ext.is_continuous or (1.0 + (y - bump) / m) > 0) else (mod_dur * dirty * 0.0001)

            dirty_q = round(dirty, cfg.currency_decimals)
            acc_q = round(ext.accrued, cfg.currency_decimals)
            results.append(
                BatchItemResult(
                    index=idx,
                    bond_id=ext.bond_id,
                    status="ok",
                    currency=ext.currency,
                    dirty_price=dirty_q,
                    accrued_interest=acc_q,
                    clean_price=round(dirty_q - acc_q, cfg.currency_decimals),
                    yield_used=y,
                    macaulay_duration=round(mac_dur, 8),
                    modified_duration=round(mod_dur, 8),
                    convexity=round(conv, 8),
                    dv01=round(dv01, cfg.currency_decimals),
                    num_cash_flows=len(ext.cash_flows),
                )
            )
        except BondEngineError as exc:
            results.append(BatchItemResult(index=idx, bond_id=bid, status="error", error=str(exc)))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    succeeded = sum(1 for r in results if r.status == "ok")
    n = len(records)
    return BatchExecutionReport(
        engine_mode="batch_scalar_float",
        total_records=n,
        succeeded=succeeded,
        failed=n - succeeded,
        elapsed_ms=elapsed_ms,
        throughput_bonds_per_sec=(n / (elapsed_ms / 1000.0)) if elapsed_ms > 0 else 0.0,
        per_bond_latency_us=(elapsed_ms * 1000.0 / n) if n > 0 else 0.0,
        results=tuple(results),
    )


def price_batch_vectorized(
    records: Sequence[BondTermSheet | dict[str, Any]],
    *,
    config: Optional[PricingConfig] = None,
    batch_size: int = 10000,
) -> BatchExecutionReport:
    """High-throughput vectorized NumPy batch pricing engine.

    Validates each record independently, chunks valid bonds into bounded 2D NumPy
    matrices (N_chunk, max_periods), evaluates DCF prices, durations, convexity,
    and central-difference DV01 without Python inner loops, and merges outputs
    deterministically by original input index.
    """
    if batch_size <= 0:
        raise ValidationError(f"batch_size must be > 0, got {batch_size}")

    cfg = config or PricingConfig()
    n = len(records)
    out: list[Optional[BatchItemResult]] = [None] * n
    extracted: list[_ExtractedBondFlows] = []
    bump_bps = float(cfg.dv01_bump_bps)
    bump = bump_bps / 10000.0

    t0 = time.perf_counter()

    for idx, raw in enumerate(records):
        bid = raw.bond_id if isinstance(raw, BondTermSheet) else str(raw.get("bond_id", f"row-{idx}"))
        try:
            bond = coerce_term_sheet(raw)
            ext = _extract_fast_flows(idx, bond, cfg)
            if not ext.cash_flows:
                out[idx] = BatchItemResult(
                    index=idx,
                    bond_id=bond.bond_id,
                    status="ok",
                    currency=ext.currency,
                    dirty_price=0.0,
                    accrued_interest=0.0,
                    clean_price=0.0,
                    yield_used=ext.yield_val,
                    macaulay_duration=0.0,
                    modified_duration=0.0,
                    convexity=0.0,
                    dv01=0.0,
                    num_cash_flows=0,
                )
            else:
                extracted.append(ext)
        except BondEngineError as exc:
            out[idx] = BatchItemResult(index=idx, bond_id=bid, status="error", error=str(exc))

    # Process extracted valid bonds in vectorized NumPy chunks
    for start in range(0, len(extracted), batch_size):
        chunk = extracted[start : start + batch_size]
        m_chunk = len(chunk)
        max_p = max(len(item.cash_flows) for item in chunk)

        cf_mat = np.zeros((m_chunk, max_p), dtype=np.float64)
        t_mat = np.zeros((m_chunk, max_p), dtype=np.float64)
        mask = np.zeros((m_chunk, max_p), dtype=bool)

        y_vec = np.empty(m_chunk, dtype=np.float64)
        freq_vec = np.empty(m_chunk, dtype=np.float64)
        cont_vec = np.empty(m_chunk, dtype=bool)
        acc_vec = np.empty(m_chunk, dtype=np.float64)

        for r_i, item in enumerate(chunk):
            k = len(item.cash_flows)
            cf_mat[r_i, :k] = item.cash_flows
            t_mat[r_i, :k] = item.times
            mask[r_i, :k] = True
            y_vec[r_i] = item.yield_val
            freq_vec[r_i] = item.comp_freq
            cont_vec[r_i] = item.is_continuous
            acc_vec[r_i] = item.accrued

        y_col = y_vec[:, None]
        m_col = freq_vec[:, None]
        cont_col = cont_vec[:, None]

        # Compute base discount factors safely
        r1 = 1.0 + y_col / m_col
        # Safe positive base for masked entries
        safe_r1 = np.where(cont_col, 1.0, r1)
        df_periodic = np.power(safe_r1, -m_col * t_mat)
        df_cont = np.exp(-y_col * t_mat)
        df = np.where(mask, np.where(cont_col, df_cont, df_periodic), 0.0)

        pv = cf_mat * df
        dirty_vec = np.sum(pv, axis=1)

        # Analytical derivatives
        dp_periodic = -(t_mat / safe_r1) * pv
        dp_cont = -t_mat * pv
        dp_vec = np.sum(np.where(cont_col, dp_cont, dp_periodic), axis=1)

        inv_m = 1.0 / m_col
        d2p_periodic = (t_mat * (t_mat + inv_m) / (safe_r1 * safe_r1)) * pv
        d2p_cont = (t_mat * t_mat) * pv
        d2p_vec = np.sum(np.where(cont_col, d2p_cont, d2p_periodic), axis=1)

        with np.errstate(divide="ignore", invalid="ignore"):
            mod_dur_vec = np.where(dirty_vec > 0.0, -dp_vec / dirty_vec, 0.0)
            mac_dur_vec = np.where(cont_vec, mod_dur_vec, mod_dur_vec * (1.0 + y_vec / freq_vec))
            conv_vec = np.where(dirty_vec > 0.0, d2p_vec / dirty_vec, 0.0)

        # Vectorized central-difference DV01
        r_dn = 1.0 + (y_col - bump) / m_col
        r_up = 1.0 + (y_col + bump) / m_col
        valid_dn = cont_col | (r_dn > 0.0)
        safe_r_dn = np.where(valid_dn & (~cont_col), r_dn, 1.0)
        df_dn = np.where(mask, np.where(cont_col, np.exp(-(y_col - bump) * t_mat), np.power(safe_r_dn, -m_col * t_mat)), 0.0)
        df_up = np.where(mask, np.where(cont_col, np.exp(-(y_col + bump) * t_mat), np.power(r_up, -m_col * t_mat)), 0.0)
        dirty_dn = np.sum(cf_mat * df_dn, axis=1)
        dirty_up = np.sum(cf_mat * df_up, axis=1)
        dv01_vec = np.where(
            valid_dn[:, 0],
            (dirty_dn - dirty_up) / (2.0 * bump_bps),
            mod_dur_vec * dirty_vec * 0.0001,
        )

        dec = cfg.currency_decimals
        for r_i, item in enumerate(chunk):
            dirty_q = round(float(dirty_vec[r_i]), dec)
            acc_q = round(float(acc_vec[r_i]), dec)
            clean_q = round(dirty_q - acc_q, dec)
            out[item.index] = BatchItemResult(
                index=item.index,
                bond_id=item.bond_id,
                status="ok",
                currency=item.currency,
                dirty_price=dirty_q,
                accrued_interest=acc_q,
                clean_price=clean_q,
                yield_used=item.yield_val,
                macaulay_duration=round(float(mac_dur_vec[r_i]), 8),
                modified_duration=round(float(mod_dur_vec[r_i]), 8),
                convexity=round(float(conv_vec[r_i]), 8),
                dv01=round(float(dv01_vec[r_i]), dec),
                num_cash_flows=len(item.cash_flows),
            )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    final_results = tuple(r for r in out if r is not None)
    succeeded = sum(1 for r in final_results if r.status == "ok")
    return BatchExecutionReport(
        engine_mode="vectorized_numpy",
        total_records=n,
        succeeded=succeeded,
        failed=n - succeeded,
        elapsed_ms=elapsed_ms,
        throughput_bonds_per_sec=(n / (elapsed_ms / 1000.0)) if elapsed_ms > 0 else 0.0,
        per_bond_latency_us=(elapsed_ms * 1000.0 / n) if n > 0 else 0.0,
        results=final_results,
    )
