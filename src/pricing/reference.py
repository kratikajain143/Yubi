"""High-precision Decimal reference bond pricing engine, YTM solver, and risk analytics."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Optional

from scipy.optimize import brentq

from src.cashflows.schedule import generate_cash_flow_schedule
from src.conventions.calendars import is_end_of_month
from src.conventions.day_count import year_fraction
from src.core.enums import (
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
)
from src.core.exceptions import ValidationError, YTMConvergenceError
from src.core.models import (
    BondTermSheet,
    BondValuationResult,
    CashFlowItem,
    CashFlowSchedule,
    PricingConfig,
)
from src.core.precision import high_precision_context, quantize_output


def _effective_compounding_frequency(bond: BondTermSheet, cfg: PricingConfig) -> int:
    if bond.compounding == CompoundingConvention.ANNUAL:
        return 1
    if bond.coupon_frequency == CouponFrequency.ZERO:
        return cfg.zero_coupon_compounding_frequency
    return int(bond.coupon_frequency)


def compute_accrued_interest(
    bond: BondTermSheet,
    schedule: Optional[CashFlowSchedule] = None,
    config: Optional[PricingConfig] = None,
) -> Decimal:
    """Compute exact unrounded accrued interest at bond.settlement_date."""
    cfg = config or PricingConfig()
    if bond.coupon_frequency == CouponFrequency.ZERO or bond.settlement_date >= bond.maturity_date:
        return Decimal("0")

    sched = schedule or generate_cash_flow_schedule(bond, cfg)
    preserve_eom = (
        bond.end_of_month
        if bond.end_of_month is not None
        else (is_end_of_month(bond.maturity_date) or is_end_of_month(bond.issue_date))
    )

    active_item: Optional[CashFlowItem] = None
    for item in sched.items:
        if item.accrual_start <= bond.settlement_date < item.accrual_end:
            active_item = item
            break

    if active_item is None:
        # Handle edge case where settlement falls between accrual_end and business-day-adjusted payment_date
        for item in sched.items:
            if item.accrual_start <= bond.settlement_date <= item.payment_date:
                active_item = item
                break

    if active_item is None:
        return Decimal("0")

    accrual_cutoff = min(bond.settlement_date, active_item.accrual_end)
    if accrual_cutoff <= active_item.accrual_start:
        return Decimal("0")

    with high_precision_context():
        active_principal = active_item.remaining_principal + active_item.principal_repayment
        yf = year_fraction(
            active_item.accrual_start,
            accrual_cutoff,
            bond.day_count,
            ref_start=active_item.ref_start,
            ref_end=active_item.ref_end,
            frequency=bond.coupon_frequency,
            preserve_eom=preserve_eom,
        )
        return active_principal * bond.coupon_rate * yf


def _discount_time(
    bond: BondTermSheet,
    item: CashFlowItem,
    preserve_eom: bool,
) -> Decimal:
    """Compute discounting time in years from settlement_date to payment_date."""
    if bond.day_count == DayCountConvention.ACT_ACT_ICMA:
        return year_fraction(
            bond.settlement_date,
            item.payment_date,
            DayCountConvention.ACT_ACT_ICMA,
            ref_start=item.ref_start,
            ref_end=item.ref_end,
            frequency=bond.coupon_frequency,
            preserve_eom=preserve_eom,
        )
    return year_fraction(
        bond.settlement_date,
        item.payment_date,
        bond.day_count,
        preserve_eom=preserve_eom,
    )


def _discount_factor(
    y: Decimal,
    t: Decimal,
    compounding: CompoundingConvention,
    freq: int,
) -> Decimal:
    """Compute Decimal discount factor DF(t) <= 1 for positive yield."""
    if t == Decimal("0"):
        return Decimal("1")
    if compounding == CompoundingConvention.CONTINUOUS:
        return (-y * t).exp()
    base = Decimal("1") + (y / Decimal(freq))
    if base <= Decimal("0"):
        raise ValidationError(
            f"Yield ({y}) implies non-positive compounding base (1 + y/{freq} = {base})."
        )
    exponent = -Decimal(freq) * t
    # Decimal.__pow__ supports fractional exponents cleanly in localcontext
    return base ** exponent


def _evaluate_dirty_and_derivatives(
    future_flows: list[tuple[CashFlowItem, Decimal]],
    y: Decimal,
    compounding: CompoundingConvention,
    freq: int,
) -> tuple[Decimal, Decimal, Decimal, list[tuple[CashFlowItem, Decimal, Decimal, Decimal]]]:
    """Compute unrounded (dirty_price, dP/dy, d2P/dy2, per-flow valuation tuples)."""
    with high_precision_context():
        dirty = Decimal("0")
        dp_dy = Decimal("0")
        d2p_dy2 = Decimal("0")
        enriched: list[tuple[CashFlowItem, Decimal, Decimal, Decimal]] = []

        if compounding != CompoundingConvention.CONTINUOUS:
            one_plus_r = Decimal("1") + (y / Decimal(freq))
            if one_plus_r <= Decimal("0"):
                raise ValidationError(
                    f"Yield ({y}) below compounding domain floor (-{freq})."
                )
            inv_m = Decimal("1") / Decimal(freq)

        for item, t in future_flows:
            df = _discount_factor(y, t, compounding, freq)
            pv = item.total_cash_flow * df
            dirty += pv
            if compounding == CompoundingConvention.CONTINUOUS:
                dp_dy += -t * pv
                d2p_dy2 += (t * t) * pv
            else:
                dp_dy += -(t / one_plus_r) * pv
                d2p_dy2 += (t * (t + inv_m) / (one_plus_r * one_plus_r)) * pv
            enriched.append((item, t, df, pv))

        return dirty, dp_dy, d2p_dy2, enriched


def solve_ytm(
    bond: BondTermSheet,
    *,
    clean_price: Optional[Decimal] = None,
    dirty_price: Optional[Decimal] = None,
    schedule: Optional[CashFlowSchedule] = None,
    config: Optional[PricingConfig] = None,
) -> tuple[Decimal, Decimal]:
    """Solve for Yield to Maturity using Brent's method + Decimal Newton polish.

    Returns (ytm, absolute_pricing_residual).
    """
    if (clean_price is None) == (dirty_price is None):
        raise ValidationError("Provide exactly one of clean_price or dirty_price to solve_ytm.")

    cfg = config or PricingConfig()
    sched = schedule or generate_cash_flow_schedule(bond, cfg)
    preserve_eom = (
        bond.end_of_month
        if bond.end_of_month is not None
        else (is_end_of_month(bond.maturity_date) or is_end_of_month(bond.issue_date))
    )

    future_items = [item for item in sched.items if item.payment_date > bond.settlement_date]
    if not future_items:
        raise YTMConvergenceError(
            f"Bond {bond.bond_id} has no future cash flows after settlement {bond.settlement_date}."
        )

    with high_precision_context():
        accrued = compute_accrued_interest(bond, sched, cfg)
        target_dirty = dirty_price if dirty_price is not None else (clean_price + accrued)  # type: ignore[operator]
        if target_dirty <= Decimal("0"):
            raise YTMConvergenceError(
                f"Target dirty price must be > 0 for YTM calculation, got {target_dirty}."
            )

        future_flows = [(item, _discount_time(bond, item, preserve_eom)) for item in future_items]
        freq = _effective_compounding_frequency(bond, cfg)
        target_float = float(target_dirty)
        flows_float = [(float(item.total_cash_flow), float(t)) for item, t in future_flows]
        is_cont = bond.compounding == CompoundingConvention.CONTINUOUS

        import math

        def obj_float(y_val: float) -> float:
            if is_cont:
                return sum(cf * math.exp(-y_val * t) for cf, t in flows_float) - target_float
            base = 1.0 + y_val / freq
            if base <= 0.0:
                return float("inf")
            return sum(cf * (base ** (-freq * t)) for cf, t in flows_float) - target_float

        low = -0.95 if is_cont else max(-float(freq) + 1e-4, -0.95)
        high = 0.50
        f_low = obj_float(low)
        f_high = obj_float(high)

        while f_high > 0.0 and high < 50.0:
            high *= 2.0
            f_high = obj_float(high)

        while f_low < 0.0 and not is_cont and low > -float(freq) + 1e-8:
            low = (-float(freq) + low) / 2.0
            f_low = obj_float(low)

        if f_low * f_high > 0.0 or not (math.isfinite(f_low) and math.isfinite(f_high)):
            raise YTMConvergenceError(
                f"Unable to bracket YTM for bond {bond.bond_id} at target dirty price {target_dirty}."
            )

        root_float = brentq(obj_float, low, high, xtol=1e-13, rtol=1e-13, maxiter=200)
        y_est = Decimal(str(root_float))

        # Decimal Newton-Raphson polish for exact Decimal residual convergence
        tol = cfg.ytm_tolerance * bond.face_value
        for _ in range(8):
            dirty_val, dp_dy, _, _ = _evaluate_dirty_and_derivatives(
                future_flows, y_est, bond.compounding, freq
            )
            residual = dirty_val - target_dirty
            if abs(residual) <= tol:
                return y_est, abs(residual)
            if dp_dy == Decimal("0"):
                break
            step = residual / dp_dy
            candidate = y_est - step
            if bond.compounding != CompoundingConvention.CONTINUOUS and (Decimal("1") + candidate / Decimal(freq)) <= Decimal("0"):
                break
            y_est = candidate

        dirty_val, _, _, _ = _evaluate_dirty_and_derivatives(
            future_flows, y_est, bond.compounding, freq
        )
        final_residual = abs(dirty_val - target_dirty)
        if final_residual > tol:
            raise YTMConvergenceError(
                f"YTM solver residual {final_residual} exceeded tolerance {tol} for {bond.bond_id}."
            )
        return y_est, final_residual


def price_bond(
    bond: BondTermSheet,
    *,
    yield_override: Optional[Decimal] = None,
    config: Optional[PricingConfig] = None,
    include_cash_flows: bool = True,
) -> BondValuationResult:
    """Price a bond deterministically using the Decimal reference DCF engine."""
    cfg = config or PricingConfig()
    schedule = generate_cash_flow_schedule(bond, cfg)
    preserve_eom = (
        bond.end_of_month
        if bond.end_of_month is not None
        else (is_end_of_month(bond.maturity_date) or is_end_of_month(bond.issue_date))
    )

    with high_precision_context():
        accrued_raw = compute_accrued_interest(bond, schedule, cfg)
        future_items = [item for item in schedule.items if item.payment_date > bond.settlement_date]

        if not future_items:
            zero = quantize_output(Decimal("0"), cfg.currency_decimals, cfg.rounding_mode)
            y_val = yield_override if yield_override is not None else (bond.market_yield or Decimal("0"))
            return BondValuationResult(
                bond_id=bond.bond_id,
                currency=bond.currency,
                settlement_date=bond.settlement_date,
                yield_used=y_val,
                dirty_price=zero,
                accrued_interest=zero,
                clean_price=zero,
                ytm=None,
                macaulay_duration=Decimal("0"),
                modified_duration=Decimal("0"),
                convexity=Decimal("0"),
                dv01=zero,
                cash_flows=(),
                ytm_residual=None,
            )

        ytm_val: Optional[Decimal] = None
        ytm_residual: Optional[Decimal] = None
        if yield_override is not None:
            y_used = yield_override
        elif bond.market_yield is not None:
            y_used = bond.market_yield
        elif bond.market_clean_price is not None:
            y_used, ytm_residual = solve_ytm(
                bond, clean_price=bond.market_clean_price, schedule=schedule, config=cfg
            )
            ytm_val = y_used
        else:
            raise ValidationError(
                f"Bond {bond.bond_id} requires market_yield, yield_override, or market_clean_price."
            )

        freq = _effective_compounding_frequency(bond, cfg)
        future_flows = [(item, _discount_time(bond, item, preserve_eom)) for item in future_items]
        dirty_raw, dp_dy, d2p_dy2, enriched = _evaluate_dirty_and_derivatives(
            future_flows, y_used, bond.compounding, freq
        )
        clean_raw = dirty_raw - accrued_raw

        if dirty_raw > Decimal("0"):
            if bond.compounding == CompoundingConvention.CONTINUOUS:
                mac_dur = -dp_dy / dirty_raw
                mod_dur = mac_dur
            else:
                one_plus_r = Decimal("1") + (y_used / Decimal(freq))
                mod_dur = -dp_dy / dirty_raw
                mac_dur = mod_dur * one_plus_r
            convexity = d2p_dy2 / dirty_raw
        else:
            mac_dur = Decimal("0")
            mod_dur = Decimal("0")
            convexity = Decimal("0")

        # DV01 via central finite difference for exact repricing consistency
        bump = cfg.dv01_bump_bps / Decimal("10000")
        if bond.compounding != CompoundingConvention.CONTINUOUS and (
            Decimal("1") + (y_used - bump) / Decimal(freq) <= Decimal("0")
        ):
            dv01_raw = mod_dur * dirty_raw * Decimal("0.0001")
        else:
            dirty_down, _, _, _ = _evaluate_dirty_and_derivatives(
                future_flows, y_used - bump, bond.compounding, freq
            )
            dirty_up, _, _, _ = _evaluate_dirty_and_derivatives(
                future_flows, y_used + bump, bond.compounding, freq
            )
            dv01_raw = (dirty_down - dirty_up) / (Decimal("2") * cfg.dv01_bump_bps)

        if ytm_val is None and clean_raw + accrued_raw > Decimal("0"):
            ytm_val = y_used
            ytm_residual = Decimal("0")

        # Quantize monetary outputs only at the final stage; ensure exact clean + accrued = dirty invariant
        accrued_q = quantize_output(accrued_raw, cfg.currency_decimals, cfg.rounding_mode)
        dirty_q = quantize_output(dirty_raw, cfg.currency_decimals, cfg.rounding_mode)
        clean_q = dirty_q - accrued_q
        dv01_q = quantize_output(dv01_raw, cfg.currency_decimals, cfg.rounding_mode)

        cf_out: tuple[CashFlowItem, ...] = ()
        if include_cash_flows:
            cf_out = tuple(
                replace(
                    item,
                    discount_time=t,
                    discount_factor=df,
                    present_value=quantize_output(pv, cfg.currency_decimals, cfg.rounding_mode),
                )
                for item, t, df, pv in enriched
            )

        return BondValuationResult(
            bond_id=bond.bond_id,
            currency=bond.currency,
            settlement_date=bond.settlement_date,
            yield_used=y_used,
            dirty_price=dirty_q,
            accrued_interest=accrued_q,
            clean_price=clean_q,
            ytm=ytm_val,
            macaulay_duration=quantize_output(mac_dur, 8, cfg.rounding_mode),
            modified_duration=quantize_output(mod_dur, 8, cfg.rounding_mode),
            convexity=quantize_output(convexity, 8, cfg.rounding_mode),
            dv01=dv01_q,
            cash_flows=cf_out,
            ytm_residual=ytm_residual,
        )


def price_sensitivity_ladder(
    bond: BondTermSheet,
    yield_shifts_bps: list[Decimal] | tuple[Decimal, ...],
    *,
    base_yield: Optional[Decimal] = None,
    config: Optional[PricingConfig] = None,
) -> list[dict[str, Decimal]]:
    """Compute actual repriced values vs duration and convexity approximations across yield shifts."""
    cfg = config or PricingConfig()
    base_res = price_bond(bond, yield_override=base_yield, config=cfg, include_cash_flows=False)
    y0 = base_res.yield_used
    p0 = base_res.dirty_price
    mod_dur = base_res.modified_duration
    conv = base_res.convexity

    ladder: list[dict[str, Decimal]] = []
    with high_precision_context():
        for shift_bps in yield_shifts_bps:
            dy = shift_bps / Decimal("10000")
            new_y = y0 + dy
            repriced = price_bond(bond, yield_override=new_y, config=cfg, include_cash_flows=False)
            dur_approx = p0 * (Decimal("1") - mod_dur * dy)
            conv_approx = p0 * (Decimal("1") - mod_dur * dy + Decimal("0.5") * conv * dy * dy)
            ladder.append(
                {
                    "shift_bps": shift_bps,
                    "yield": new_y,
                    "actual_dirty_price": repriced.dirty_price,
                    "actual_clean_price": repriced.clean_price,
                    "duration_approx_dirty": quantize_output(dur_approx, cfg.currency_decimals, cfg.rounding_mode),
                    "convexity_approx_dirty": quantize_output(conv_approx, cfg.currency_decimals, cfg.rounding_mode),
                }
            )
    return ladder
