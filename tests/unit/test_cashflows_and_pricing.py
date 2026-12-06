"""Unit tests for cash-flow scheduling, DCF pricing, YTM, risk metrics, elasticity, and market data."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
from pathlib import Path
import pytest

from src.cashflows.schedule import generate_cash_flow_schedule
from src.core.enums import (
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    ElasticityClassification,
)
from src.core.exceptions import MarketDataError
from src.core.models import AmortizationEntry, BondTermSheet
from src.elasticity.demand import (
    ElasticityParameters,
    evaluate_demand_elasticity,
    run_price_shock_scenarios,
)
from src.market_data.models import validate_snapshot_records
from src.market_data.provider import CSVMarketDataProvider, JSONMarketDataProvider
from src.market_data.synthetic import (
    export_snapshot_csv,
    export_snapshot_json,
    generate_synthetic_snapshot,
)
from src.pricing.reference import price_bond, solve_ytm


def test_par_bond_closed_form_oracle(standard_semiannual_bond: BondTermSheet) -> None:
    """When coupon_rate == market_yield on coupon date, clean & dirty price equal face value."""
    res = price_bond(standard_semiannual_bond)
    assert res.accrued_interest == Decimal("0.000000")
    assert res.clean_price == Decimal("1000.000000")
    assert res.dirty_price == Decimal("1000.000000")

    # Independent closed-form annuity oracle for 4-year semiannual 6% bond at 8% yield
    # 8 periods, c = 30, F = 1000, r = 0.04
    r = 0.04
    n = 8
    oracle_price = sum(30.0 / ((1.0 + r) ** k) for k in range(1, n + 1)) + 1000.0 / ((1.0 + r) ** n)
    oracle_mac_dur = (
        sum((k * 0.5) * (30.0 / ((1.0 + r) ** k)) for k in range(1, n + 1))
        + (n * 0.5) * (1000.0 / ((1.0 + r) ** n))
    ) / oracle_price

    res_8pct = price_bond(standard_semiannual_bond, yield_override=Decimal("0.08"))
    assert abs(float(res_8pct.dirty_price) - oracle_price) < 1e-6
    assert abs(float(res_8pct.macaulay_duration) - oracle_mac_dur) < 1e-6


def test_zero_coupon_and_continuous_compounding() -> None:
    zcb = BondTermSheet(
        bond_id="ZCB-5Y",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0"),
        coupon_frequency=CouponFrequency.ZERO,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2030, 1, 1),
        settlement_date=date(2025, 1, 1),
        day_count=DayCountConvention.ACT_365F,
        compounding=CompoundingConvention.CONTINUOUS,
        market_yield=Decimal("0.05"),
    )
    res = price_bond(zcb)
    t = (date(2030, 1, 1) - date(2025, 1, 1)).days / 365.0
    oracle = 1000.0 * math.exp(-0.05 * t)
    assert res.accrued_interest == Decimal("0.000000")
    assert abs(float(res.dirty_price) - oracle) < 1e-5
    assert abs(float(res.macaulay_duration) - t) < 1e-6
    assert res.modified_duration == res.macaulay_duration


def test_amortizing_bond_schedule_and_pricing() -> None:
    amort_bond = BondTermSheet(
        bond_id="AMORT-2Y",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
        coupon_frequency=CouponFrequency.SEMIANNUAL,
        issue_date=date(2025, 1, 1),
        maturity_date=date(2027, 1, 1),
        settlement_date=date(2025, 1, 1),
        day_count=DayCountConvention.THIRTY_360_US,
        market_yield=Decimal("0.08"),
        amortization_schedule=(
            AmortizationEntry(date(2025, 7, 1), Decimal("250")),
            AmortizationEntry(date(2026, 1, 1), Decimal("250")),
            AmortizationEntry(date(2026, 7, 1), Decimal("250")),
        ),
    )
    sched = generate_cash_flow_schedule(amort_bond)
    assert sched.total_principal == Decimal("1000")
    assert [item.principal_repayment for item in sched.items] == [
        Decimal("250"),
        Decimal("250"),
        Decimal("250"),
        Decimal("250"),
    ]
    # Because coupon rate == yield on coupon date, par amortizing bond still prices at 1000!
    res = price_bond(amort_bond)
    assert abs(res.dirty_price - Decimal("1000")) < Decimal("1e-5")


def test_stub_periods_short_first_and_last() -> None:
    bond = BondTermSheet(
        bond_id="STUB-BOND",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.06"),
        coupon_frequency=CouponFrequency.SEMIANNUAL,
        issue_date=date(2025, 3, 1),
        first_coupon_date=date(2025, 7, 1),
        last_coupon_date=date(2027, 1, 1),
        maturity_date=date(2027, 4, 1),
        settlement_date=date(2025, 3, 1),
        day_count=DayCountConvention.ACT_ACT_ICMA,
        market_yield=Decimal("0.055"),
    )
    sched = generate_cash_flow_schedule(bond)
    assert sched.items[0].accrual_start == date(2025, 3, 1)
    assert sched.items[0].accrual_end == date(2025, 7, 1)
    assert sched.items[-1].accrual_start == date(2027, 1, 1)
    assert sched.items[-1].accrual_end == date(2027, 4, 1)
    assert sched.items[0].coupon_amount < Decimal("30")
    assert sched.items[-1].coupon_amount < Decimal("30")


def test_ytm_solver_roundtrip_between_coupons() -> None:
    bond = BondTermSheet(
        bond_id="YTM-MID",
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
        coupon_frequency=CouponFrequency.QUARTERLY,
        issue_date=date(2024, 1, 1),
        maturity_date=date(2029, 1, 1),
        settlement_date=date(2026, 5, 19),
        day_count=DayCountConvention.ACT_365F,
        market_yield=Decimal("0.0642"),
    )
    priced = price_bond(bond)
    solved_y, residual = solve_ytm(bond, clean_price=priced.clean_price)
    assert abs(solved_y - Decimal("0.0642")) < Decimal("1e-7")
    assert residual < Decimal("1e-6")


def test_elasticity_engine_classifications_and_scenarios() -> None:
    params = ElasticityParameters(
        baseline_price=Decimal("100"),
        baseline_quantity=Decimal("1000"),
        elasticity=Decimal("1.5"),
    )
    up_5 = evaluate_demand_elasticity(params, Decimal("105"))
    assert up_5.classification == ElasticityClassification.ELASTIC
    assert up_5.quantity_demanded < Decimal("1000")
    # 1000 * (1.05)^(-1.5) ~= 929.428629
    assert abs(float(up_5.quantity_demanded) - 1000.0 * (1.05 ** -1.5)) < 1e-5

    sweep = run_price_shock_scenarios(params, [Decimal("-10"), Decimal("0"), Decimal("10")])
    assert sweep[0].quantity_demanded > sweep[1].quantity_demanded > sweep[2].quantity_demanded


def test_market_data_csv_json_roundtrip_and_validation(tmp_path: Path) -> None:
    snap = generate_synthetic_snapshot(count=6, seed=7)
    assert snap.is_synthetic is True

    csv_path = export_snapshot_csv(snap, tmp_path / "quotes.csv")
    json_path = export_snapshot_json(snap, tmp_path / "snapshot.json")

    loaded_csv = CSVMarketDataProvider(csv_path, is_synthetic=True).load_snapshot(
        valuation_timestamp=snap.valuation_timestamp
    )
    loaded_json = JSONMarketDataProvider(json_path).load_snapshot()
    assert len(loaded_csv.quotes) == 6
    assert len(loaded_json.quotes) == 6
    assert len(loaded_json.yield_curves) == len(snap.yield_curves)

    # Duplicate bond detection
    with pytest.raises(MarketDataError, match="Duplicate"):
        validate_snapshot_records([snap.quotes[0], snap.quotes[0]], [], valuation_timestamp=snap.valuation_timestamp)

    # Future leakage detection
    with pytest.raises(MarketDataError, match="Future market data leakage"):
        validate_snapshot_records(
            list(snap.quotes),
            [],
            valuation_timestamp=snap.valuation_timestamp - timedelta(days=1),
        )

    # Stale data detection
    with pytest.raises(MarketDataError, match="Stale"):
        validate_snapshot_records(
            list(snap.quotes),
            [],
            valuation_timestamp=snap.valuation_timestamp + timedelta(days=30),
            max_staleness=timedelta(days=7),
        )
