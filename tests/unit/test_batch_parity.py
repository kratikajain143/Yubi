"""Batch pricing parity and fault-isolation tests."""

from datetime import date
from decimal import Decimal

from src.batch.vectorized import (
    price_batch_reference,
    price_batch_scalar_loop,
    price_batch_vectorized,
)
from src.market_data.synthetic import generate_synthetic_snapshot


def test_batch_parity_across_all_three_engines() -> None:
    snap = generate_synthetic_snapshot(count=60, seed=123)
    bonds = [q.to_term_sheet() for q in snap.quotes]

    ref_report = price_batch_reference(bonds)
    scalar_report = price_batch_scalar_loop(bonds)
    vec_report = price_batch_vectorized(bonds, batch_size=25)

    assert ref_report.succeeded == 60
    assert scalar_report.succeeded == 60
    assert vec_report.succeeded == 60

    for ref_r, sca_r, vec_r in zip(ref_report.results, scalar_report.results, vec_report.results):
        assert ref_r.bond_id == sca_r.bond_id == vec_r.bond_id
        assert ref_r.status == sca_r.status == vec_r.status == "ok"
        assert abs(vec_r.dirty_price - ref_r.dirty_price) <= 1e-4
        assert abs(vec_r.clean_price - ref_r.clean_price) <= 1e-4
        assert abs(vec_r.accrued_interest - ref_r.accrued_interest) <= 1e-4
        assert abs(vec_r.macaulay_duration - ref_r.macaulay_duration) <= 1e-5
        assert abs(vec_r.modified_duration - ref_r.modified_duration) <= 1e-5
        assert abs(vec_r.convexity - ref_r.convexity) <= 1e-4
        assert abs(vec_r.dv01 - ref_r.dv01) <= 1e-4
        assert abs(vec_r.dirty_price - sca_r.dirty_price) <= 1e-5


def test_batch_isolates_malformed_records_and_preserves_order() -> None:
    snap = generate_synthetic_snapshot(count=4, seed=9)
    valid_dicts = [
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
            "market_yield": str(q.market_yield),
        }
        for q in snap.quotes
    ]
    bad_record_1 = {
        "bond_id": "BAD-NEG-FACE",
        "currency": "USD",
        "face_value": "-1000",
        "coupon_rate": "0.05",
        "coupon_frequency": 2,
        "issue_date": "2025-01-01",
        "maturity_date": "2030-01-01",
        "settlement_date": "2026-01-01",
        "day_count": "ACT/ACT_ICMA",
        "market_yield": "0.05",
    }
    bad_record_2 = {
        "bond_id": "BAD-DATE",
        "currency": "USD",
        "face_value": "1000",
        "coupon_rate": "0.05",
        "coupon_frequency": 2,
        "issue_date": "2031-01-01",
        "maturity_date": "2030-01-01",
        "settlement_date": "2026-01-01",
        "day_count": "ACT/ACT_ICMA",
        "market_yield": "0.05",
    }
    mixed = [valid_dicts[0], bad_record_1, valid_dicts[1], bad_record_2, valid_dicts[2]]
    report = price_batch_vectorized(mixed, batch_size=2)
    assert report.total_records == 5
    assert report.succeeded == 3
    assert report.failed == 2
    assert [r.index for r in report.results] == [0, 1, 2, 3, 4]
    assert [r.status for r in report.results] == ["ok", "error", "ok", "error", "ok"]
    assert report.results[1].bond_id == "BAD-NEG-FACE"
    assert report.results[3].bond_id == "BAD-DATE"
