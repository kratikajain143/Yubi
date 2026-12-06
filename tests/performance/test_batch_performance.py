"""pytest-benchmark performance tests for single and batch pricing."""

import pytest

from src.batch.vectorized import price_batch_vectorized
from src.market_data.synthetic import generate_synthetic_snapshot
from src.pricing.reference import price_bond


@pytest.fixture(scope="module")
def sample_1000_bonds():
    snap = generate_synthetic_snapshot(count=1000, seed=42)
    return [q.to_term_sheet() for q in snap.quotes]


def test_benchmark_single_reference_bond(benchmark, sample_1000_bonds) -> None:
    bond = sample_1000_bonds[0]
    res = benchmark(price_bond, bond)
    assert res.dirty_price > 0


def test_benchmark_batch_vectorized_1000(benchmark, sample_1000_bonds) -> None:
    report = benchmark(price_batch_vectorized, sample_1000_bonds, batch_size=1000)
    assert report.succeeded == 1000
