"""Integration and concurrency tests for the FastAPI REST API."""

from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient

from src.api.app import create_app


def _sample_bond_payload() -> dict:
    return {
        "bond": {
            "bond_id": "API-TEST-5Y",
            "face_value": "1000",
            "coupon_rate": "0.06",
            "coupon_frequency": 2,
            "issue_date": "2025-01-15",
            "maturity_date": "2030-01-15",
            "settlement_date": "2026-01-15",
            "currency": "USD",
            "market_yield": "0.06",
            "day_count": "ACT/ACT_ICMA",
            "business_day_convention": "UNADJUSTED",
            "holiday_calendar": "NONE",
            "compounding": "PERIODIC",
        },
        "include_cash_flows": True,
    }


def test_api_endpoints_end_to_end() -> None:
    app = create_app()
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"
        assert "X-Request-ID" in r_health.headers

        r_mkt = client.get("/market-data?count=5")
        assert r_mkt.status_code == 200
        assert r_mkt.json()["is_synthetic"] is True
        assert len(r_mkt.json()["quotes"]) == 5

        payload = _sample_bond_payload()
        r_price = client.post("/bonds/price", json=payload)
        assert r_price.status_code == 200
        body = r_price.json()
        assert body["clean_price"] == 1000.0
        assert body["dirty_price"] == 1000.0
        assert len(body["cash_flows"]) == 8

        r_cf = client.post("/bonds/cashflows", json=payload)
        assert r_cf.status_code == 200
        assert len(r_cf.json()["items"]) == 10

        r_ytm = client.post(
            "/bonds/yield",
            json={"bond": payload["bond"], "clean_price": "1000"},
        )
        assert r_ytm.status_code == 200
        assert abs(r_ytm.json()["ytm"] - 0.06) < 1e-8

        r_sens = client.post("/bonds/sensitivity", json={"bond": payload["bond"]})
        assert r_sens.status_code == 200
        assert len(r_sens.json()["points"]) == 11

        r_elas = client.post(
            "/demand/elasticity",
            json={"baseline_price": "100", "baseline_quantity": "1000", "elasticity": "1.25"},
        )
        assert r_elas.status_code == 200
        assert r_elas.json()["classification"] == "ELASTIC"

        # Batch with one valid and one invalid record
        batch_req = {
            "bonds": [
                payload["bond"],
                {**payload["bond"], "bond_id": "BAD-BOND", "face_value": "-500"},
            ],
            "mode": "vectorized",
        }
        r_batch = client.post("/bonds/batch-price", json=batch_req)
        assert r_batch.status_code == 200
        b_data = r_batch.json()
        assert b_data["succeeded"] == 1
        assert b_data["failed"] == 1

        # CSV upload endpoint
        csv_content = (
            "bond_id,currency,face_value,coupon_rate,coupon_frequency,issue_date,maturity_date,settlement_date,day_count,market_yield\n"
            "CSV-1,USD,1000,0.05,2,2025-01-15,2028-01-15,2026-01-15,ACT/ACT_ICMA,0.05\n"
            "CSV-BAD,USD,-100,0.05,2,2025-01-15,2028-01-15,2026-01-15,ACT/ACT_ICMA,0.05\n"
        )
        r_csv = client.post(
            "/bonds/batch-price-csv",
            files={"file": ("test.csv", csv_content.encode("utf-8"), "text/csv")},
        )
        assert r_csv.status_code == 200
        assert r_csv.json()["succeeded"] == 1
        assert r_csv.json()["failed"] == 1

        r_summary = client.get("/analytics/summary")
        assert r_summary.status_code == 200
        assert r_summary.json()["total_bonds_processed"] >= 27


def test_api_validation_errors_and_concurrency() -> None:
    app = create_app()
    with TestClient(app) as client:
        bad = _sample_bond_payload()
        bad["bond"]["settlement_date"] = "2035-01-01"
        r_err = client.post("/bonds/price", json=bad)
        assert r_err.status_code == 422

        def call_price(i: int) -> float:
            p = _sample_bond_payload()
            p["bond"]["bond_id"] = f"CONC-{i}"
            resp = client.post("/bonds/price", json=p)
            assert resp.status_code == 200
            return resp.json()["clean_price"]

        with ThreadPoolExecutor(max_workers=8) as pool:
            prices = list(pool.map(call_price, range(24)))
        assert all(p == 1000.0 for p in prices)
