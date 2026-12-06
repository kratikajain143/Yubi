"""Property-based financial invariant verification tests using Hypothesis."""

from datetime import date, timedelta
from decimal import Decimal
from hypothesis import given, settings, strategies as st

from src.cashflows.schedule import generate_cash_flow_schedule
from src.core.enums import CompoundingConvention, CouponFrequency, DayCountConvention
from src.core.models import BondTermSheet
from src.elasticity.demand import ElasticityParameters, evaluate_demand_elasticity
from src.pricing.reference import price_bond, solve_ytm
from src.validation.invariants import (
    verify_elasticity_invariants,
    verify_schedule_invariants,
    verify_valuation_invariants,
)

_NON_ICMA_DCS = [
    DayCountConvention.ACT_ACT_ISDA,
    DayCountConvention.ACT_360,
    DayCountConvention.ACT_365F,
    DayCountConvention.THIRTY_360_US,
    DayCountConvention.THIRTY_E_360,
]


@settings(max_examples=40, deadline=None)
@given(
    face=st.decimals(min_value=Decimal("100"), max_value=Decimal("100000"), places=2),
    coupon_pct=st.decimals(min_value=Decimal("0.5"), max_value=Decimal("15.0"), places=2),
    freq=st.sampled_from([CouponFrequency.ANNUAL, CouponFrequency.SEMIANNUAL, CouponFrequency.QUARTERLY]),
    dc=st.sampled_from([DayCountConvention.ACT_ACT_ICMA] + _NON_ICMA_DCS),
    years=st.integers(min_value=1, max_value=15),
    settle_offset=st.integers(min_value=0, max_value=360),
    y1_pct=st.decimals(min_value=Decimal("0.5"), max_value=Decimal("12.0"), places=2),
    dy_bps=st.integers(min_value=5, max_value=300),
)
def test_property_pricing_invariants_and_monotonicity(
    face: Decimal,
    coupon_pct: Decimal,
    freq: CouponFrequency,
    dc: DayCountConvention,
    years: int,
    settle_offset: int,
    y1_pct: Decimal,
    dy_bps: int,
) -> None:
    issue = date(2024, 1, 15)
    maturity = date(2024 + years, 1, 15)
    settle = min(issue + timedelta(days=settle_offset), maturity - timedelta(days=1))
    y1 = y1_pct / Decimal("100")
    y2 = y1 + Decimal(dy_bps) / Decimal("10000")

    bond = BondTermSheet(
        bond_id="HYP-BOND",
        face_value=face,
        coupon_rate=coupon_pct / Decimal("100"),
        coupon_frequency=freq,
        issue_date=issue,
        maturity_date=maturity,
        settlement_date=settle,
        day_count=dc,
        compounding=CompoundingConvention.PERIODIC,
        market_yield=y1,
    )

    sched = generate_cash_flow_schedule(bond)
    verify_schedule_invariants(bond, sched)

    res1_a = price_bond(bond)
    res1_b = price_bond(bond)
    # Invariant 1: Exact determinism
    assert res1_a == res1_b
    # Invariant 2: Dirty = Clean + Accrued
    verify_valuation_invariants(bond, res1_a)

    # Invariant 3: Increasing yield strictly decreases price
    res2 = price_bond(bond, yield_override=y2)
    verify_valuation_invariants(bond, res2)
    assert res2.dirty_price < res1_a.dirty_price
    assert res2.clean_price < res1_a.clean_price


@settings(max_examples=25, deadline=None)
@given(
    coupon_pct=st.decimals(min_value=Decimal("1.0"), max_value=Decimal("10.0"), places=2),
    yield_pct=st.decimals(min_value=Decimal("1.0"), max_value=Decimal("12.0"), places=2),
    dc=st.sampled_from([DayCountConvention.ACT_ACT_ICMA, DayCountConvention.THIRTY_360_US, DayCountConvention.ACT_365F]),
)
def test_property_ytm_roundtrip(
    coupon_pct: Decimal,
    yield_pct: Decimal,
    dc: DayCountConvention,
) -> None:
    bond = BondTermSheet(
        bond_id="HYP-YTM",
        face_value=Decimal("1000"),
        coupon_rate=coupon_pct / Decimal("100"),
        coupon_frequency=CouponFrequency.SEMIANNUAL,
        issue_date=date(2024, 3, 15),
        maturity_date=date(2029, 3, 15),
        settlement_date=date(2026, 6, 15),
        day_count=dc,
        market_yield=yield_pct / Decimal("100"),
    )
    priced = price_bond(bond)
    ytm, residual = solve_ytm(bond, clean_price=priced.clean_price)
    assert abs(ytm - (yield_pct / Decimal("100"))) < Decimal("1e-7")
    assert residual < Decimal("1e-5")


@settings(max_examples=30, deadline=None)
@given(
    p0=st.decimals(min_value=Decimal("50"), max_value=Decimal("200"), places=2),
    q0=st.decimals(min_value=Decimal("10"), max_value=Decimal("10000"), places=2),
    eps=st.decimals(min_value=Decimal("0.0"), max_value=Decimal("4.0"), places=2),
    new_p=st.decimals(min_value=Decimal("50"), max_value=Decimal("200"), places=2),
)
def test_property_elasticity_invariants(
    p0: Decimal,
    q0: Decimal,
    eps: Decimal,
    new_p: Decimal,
) -> None:
    params = ElasticityParameters(baseline_price=p0, baseline_quantity=q0, elasticity=eps)
    res = evaluate_demand_elasticity(params, new_p)
    verify_elasticity_invariants(params, res)
