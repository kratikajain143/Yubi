# Yubi Engineering Campus Challenge — High-Precision Bond Pricing Engine

**Problem Statement 1:** Deterministic, high-throughput fixed-income bond pricing engine handling market data validation, complex term-sheet conventions, day-count fractions, cash-flow schedules, vectorized batch valuation, and price elasticity of demand.

---

## Key Features

- **Dual-Path Valuation Architecture**:
  - **Reference Engine (`src/pricing/reference.py`)**: Audit-grade Python `Decimal` arithmetic (`prec = 28`) with explicit final-stage currency rounding (`ROUND_HALF_EVEN` / `ROUND_HALF_UP`).
  - **Vectorized Batch Engine (`src/batch/vectorized.py`)**: Bounded-chunk 2D NumPy matrix pricer cross-verified against the `Decimal` reference path within strict tolerances (`<= 1e-4` currency units / `<= 1e-5` duration), with per-record fault isolation.
- **Explicit Financial Conventions (`src/conventions/`)**:
  - **6 Day-Count Conventions**: `ACT/ACT_ISDA`, `ACT/ACT_ICMA` (regular + notional-period stubs; explicitly rejects underspecified schedules), `ACT/360`, `ACT/365F`, `30/360_US` (SIA Bond Basis with Feb EOM rules), and `30E/360`.
  - **Business-Day Rules & Calendars**: `UNADJUSTED`, `FOLLOWING`, `MODIFIED_FOLLOWING`, `PRECEDING` across `NONE`, `WEEKEND_ONLY`, `US_SIFMA`, `INDIA_NSE`, `TARGET`, plus custom holiday lists.
- **Cash-Flow Schedule Engine (`src/cashflows/`)**:
  - Annual, semiannual, quarterly, monthly, and zero-coupon bonds.
  - Short/long first and last stubs (`first_coupon_date`, `last_coupon_date`), end-of-month preservation, and principal amortization schedules.
- **Risk Analytics & YTM Solver (`src/pricing/`)**:
  - Dirty price, accrued interest, clean price (`Clean = Dirty - Accrued`), Macaulay duration, Modified duration, Convexity, central-difference DV01, yield sensitivity ladders, and bracketed Brent + Decimal Newton-Raphson YTM solver.
- **Price Elasticity of Demand (`src/elasticity/`)**:
  - Strictly decoupled constant-elasticity demand model $Q(P) = Q_0 (P/P_0)^{-\varepsilon}$ with elastic/unit-elastic/inelastic classification, arc elasticity, notional revenue, and price-shock sweeps.
- **Market Data Layer (`src/market_data/`)**:
  - CSV/JSON ingestion, deterministic synthetic snapshot generator (clearly labeled `is_synthetic=True`), duplicate/missing/stale/future-leakage validation, and sovereign benchmark yield curves.
- **FastAPI REST API + Enterprise React Dashboard**:
  - Standalone OpenAPI backend (`/docs`) and React + TypeScript + Tailwind + Recharts workbench served together.

---

## System Architecture

```text
+-------------------------------------------------------------------+
|                  React + Vite + TypeScript Dashboard               |
|  Overview & Telemetry | Pricer & Cash Flows | Sensitivity | Batch  |
+----------------------------------+--------------------------------+
                                   | HTTP/JSON (REST)
+----------------------------------v--------------------------------+
|                     FastAPI REST Layer (src/api)                  |
|   Pydantic v2 Schemas | Request-ID Middleware | Telemetry Store   |
+-------+------------------+------------------+-------------+-------+
        |                  |                  |             |
+-------v------+   +-------v------+   +-------v----+  +-----v-------+
| Market Data  |   | Reference    |   | Vectorized |  | Demand      |
| Validation   |   | Decimal DCF  |   | NumPy      |  | Elasticity  |
| CSV/JSON/Gen |   | & Brent YTM  |   | Batch      |  | Engine      |
+-------+------+   +-------+------+   +-----+------+  +-------------+
        |                  |                |
        +------------------+----------------+
                           |
+--------------------------v----------------------------------------+
|       Conventions & Cash-Flow Core (src/conventions, cashflows)   |
|    Day-Count Fractions | Calendars | Stub & Amortization Scheds   |
+-------------------------------------------------------------------+
```

---

## Technology Stack

- **Backend & Core**: Python 3.12, `decimal.Decimal`, NumPy `2.5.5`, Pandas `3.1.2`, SciPy `1.18.1`, Pydantic `2.14.4`, FastAPI `0.165.1`, Uvicorn `0.55.0`.
- **Frontend**: React 19, TypeScript 5.8, Vite 6.3, Tailwind CSS 3.4, Recharts 2.15.
- **Testing & Benchmarking**: Pytest `9.2.0`, Hypothesis `6.170.28`, `pytest-benchmark` `5.3.1`, `httpx` `0.29.0`, `psutil` `7.2.2`.
- **Reproducibility**: Exact pinned `requirements.txt`, `pyproject.toml`, `frontend/package-lock.json`, `Dockerfile`, `docker-compose.yml`, and `Makefile`.

---

## Mathematical Pricing & Day-Count Methodology

### Discounted Cash-Flow Valuation
Cash flows strictly after `settlement_date` ($t_{\text{pay}} > t_{\text{settle}}$) are discounted back to settlement. On `settlement_date == maturity_date`, zero future cash flows remain (`dirty = accrued = clean = 0`).

- **Periodic Compounding** ($m \in \{1, 2, 4, 12\}$; defaults to `coupon_frequency`, or `2` for zero-coupon):
  $$DF(t_i) = \left(1 + \frac{y}{m}\right)^{-m t_i}$$
- **Continuous Compounding**:
  $$DF(t_i) = \exp(-y \cdot t_i)$$
- **Dirty & Clean Price**:
  $$P_{\text{dirty}} = \sum_{i} CF_i \cdot DF(t_i), \qquad P_{\text{clean}} = P_{\text{dirty}} - AI$$
- **Accrued Interest ($AI$)**:
  $$AI = P_{\text{active}} \cdot c \cdot \text{YF}(t_{\text{acc,start}}, t_{\text{settle}})$$
- **Duration, Convexity & DV01**:
  $$D_{\text{mac}} = \frac{\sum_i t_i PV_i}{P_{\text{dirty}}}, \qquad D_{\text{mod}} = \begin{cases} D_{\text{mac}} / (1 + y/m) & \text{periodic} \\ D_{\text{mac}} & \text{continuous} \end{cases}$$
  $$\text{DV01} = \frac{P(y - 1\text{bp}) - P(y + 1\text{bp})}{2}$$

### Day-Count Conventions
| Convention | Formula / Rule |
|---|---|
| `ACT/ACT_ISDA` | Year-by-year split: $\sum \text{days}_y / (366 \text{ if leap else } 365)$ |
| `ACT/ACT_ICMA` | $\text{days}(d_1, d_2) / (m \cdot \text{days}(r_{\text{start}}, r_{\text{end}}))$ with notional-period stub handling |
| `ACT/360` | $(d_2 - d_1).\text{days} / 360$ |
| `ACT/365F` | $(d_2 - d_1).\text{days} / 365$ |
| `30/360_US` | SIA Bond Basis with Feb end-of-month and 31st day adjustments over 360 |
| `30E/360` | Eurobond basis: $D_1 = \min(D_1, 30),\; D_2 = \min(D_2, 30)$ over 360 |

---

## REST API Endpoints

Interactive OpenAPI docs are available at `http://localhost:8000/docs` when running.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Service status, version, sample snapshot check |
| `GET` | `/market-data` | Synthetic quotes, benchmark rates, yield curves (`is_synthetic=true`) |
| `POST` | `/bonds/price` | High-precision Decimal DCF price, risk metrics & discounted schedule |
| `POST` | `/bonds/cashflows` | Full contractual coupon & amortization cash-flow schedule |
| `POST` | `/bonds/yield` | Brent + Decimal Newton YTM solver with convergence residual |
| `POST` | `/bonds/sensitivity` | Repriced ladder vs Duration & Convexity approximations |
| `POST` | `/bonds/batch-price` | Vectorized / scalar / reference batch valuation with error isolation |
| `POST` | `/bonds/batch-price-csv` | Multipart CSV upload batch pricing |
| `POST` | `/demand/elasticity` | Constant-elasticity demand shock simulation |
| `GET` | `/analytics/summary` | Portfolio summary & live P50/P95/P99 latency telemetry |
| `GET` | `/benchmarks` | Latest persisted multi-scale benchmark report JSON |

### Sample Request (`POST /bonds/price`)
```json
{
  "bond": {
    "bond_id": "UST-5Y-PAR",
    "face_value": "1000",
    "coupon_rate": "0.06",
    "coupon_frequency": 2,
    "issue_date": "2025-01-15",
    "maturity_date": "2030-01-15",
    "settlement_date": "2026-01-15",
    "currency": "USD",
    "market_yield": "0.06",
    "day_count": "ACT/ACT_ICMA",
    "compounding": "PERIODIC"
  }
}
```
Response excerpt: `dirty_price: 1000.0`, `accrued_interest: 0.0`, `clean_price: 1000.0`, `modified_duration: 3.4926...`.

---

## Repository Structure

```text
yubi/
├── README.md
├── SUBMISSION.md
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
├── Makefile
├── src/
│   ├── api/            # FastAPI app, schemas, middleware
│   ├── core/           # Domain models, enums, exceptions, Decimal precision
│   ├── market_data/    # CSV/JSON providers, validator, synthetic generator
│   ├── conventions/    # Day-count rules & deterministic holiday calendars
│   ├── cashflows/      # Schedule generator (stubs & amortization)
│   ├── pricing/        # Reference Decimal DCF engine, YTM solver, risk
│   ├── elasticity/     # Decoupled price elasticity of demand engine
│   ├── batch/          # Vectorized NumPy batch pricer
│   ├── analytics/      # Portfolio aggregation & telemetry
│   ├── validation/     # Runtime invariant verifiers
│   └── utils/          # Structured JSON logging
├── frontend/           # React + Vite + TypeScript + Tailwind + Recharts
├── tests/              # unit/, integration/, edge_cases/, invariants/, performance/
├── data/               # sample/ and generated/ deterministic synthetic datasets
├── benchmarks/         # Multi-scale benchmark runner & JSON/CSV results
├── scripts/            # Sample data generator & cross-platform runner
└── docs/               # Architecture specification & development audit log
```

---

## One-Command Execution & Setup

### Linux / macOS (`Makefile`)
```bash
make run
```
Installs pinned Python dependencies in `.venv`, builds the React production bundle, generates deterministic synthetic sample data, and serves both the FastAPI backend and frontend dashboard at **`http://localhost:8000`**.

### Cross-Platform (Windows / Linux / macOS)
```bash
python scripts/run_all.py
```

### Docker (Pinned Production Container)
```bash
make docker-build
make docker-run
# or: docker compose up --build
```

---

## Testing & Benchmarking

```bash
# Run unit, edge-case, Hypothesis invariant, and API integration suites
make test

# Run pytest directly
pytest tests/ -v

# Run multi-scale benchmarks (100, 1,000, 10,000, 100,000 bonds)
make benchmark
```

---

## Known Limitations

- **Callable/Puttable Bonds**: `is_callable` and `is_puttable` term-sheet flags and exercise dates/prices are validated and carried in the domain model, while valuation currently uses deterministic yield-to-maturity DCF rather than a stochastic interest-rate tree / OAS lattice.
- **Lunar / Variable Exchange Holidays**: `INDIA_NSE` includes deterministic fixed national holidays and weekends; variable lunar holidays require passing `custom_holidays`.
- **Single-Node Execution**: Batch pricing targets single-node vectorized throughput; 10x horizontal scaling is documented in `SUBMISSION.md` and `docs/architecture.md`.
