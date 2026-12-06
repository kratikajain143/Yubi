# Phase 1: System Architecture, Financial Conventions & Requirements Checklist

## 1. Repository Structure

```text
yubi/ (repository root)
├── README.md
├── SUBMISSION.md                 # Strictly <= 800 words, 8 required sections
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml                # Pinned Python dependencies & project config
├── requirements.txt              # Exact pinned lockfile for reproducible builds
├── Makefile                      # One-command run, test, benchmark, docker-build, clean
├── src/
│   ├── core/                     # Domain models, enums, exceptions, config, Decimal precision
│   ├── conventions/              # Day-count conventions, business-day & holiday calendars
│   ├── cashflows/                # Schedule & cash-flow generator (regular, stubs, amortizing)
│   ├── market_data/              # Ingestion (CSV/JSON), validation, snapshots, synthetic generator
│   ├── pricing/                  # Decimal reference DCF pricer, YTM Brent solver, risk metrics
│   ├── elasticity/               # Constant-elasticity demand model & scenario impact engine
│   ├── batch/                    # Vectorized NumPy batch pricer & isolated error handling
│   ├── analytics/                # Portfolio aggregation & benchmark telemetry store
│   ├── validation/               # Input & invariant verification helpers
│   ├── utils/                    # Shared deterministic helpers & structured logging
│   └── api/                      # FastAPI REST endpoints, Pydantic schemas, middleware
├── frontend/                     # React + Vite + TypeScript + Tailwind CSS + Recharts
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── edge_cases/
│   ├── invariants/
│   ├── performance/
│   └── fixtures/
├── data/
│   ├── sample/                   # Deterministic synthetic market data & sample CSVs
│   └── generated/                # Reproducible generator outputs
├── benchmarks/                   # Scale benchmarks (100 to 100,000 bonds) & JSON outputs
├── scripts/                      # Data generation, validation, and runner scripts
└── docs/                         # Architecture, conventions, development & AI audit log
```

## 2. Financial Conventions & Mathematical Assumptions

### 2.1 Numerical Precision & Rounding
- Reference pricing engine uses Python `decimal.Decimal` with working context precision `prec = 28` and `ROUND_HALF_EVEN`.
- Intermediate values (accrual fractions, discount factors, present values) are **never** rounded.
- Final currency outputs (`clean_price`, `dirty_price`, `accrued_interest`, `dv01`) apply configurable currency rounding (default: 6 decimal places for unit precision, or 2/4 per currency config, with `ROUND_HALF_EVEN` or `ROUND_HALF_UP`).
- Vectorized batch engine uses IEEE-754 `float64` NumPy arrays and is cross-verified against the `Decimal` reference engine within `1e-8` absolute/relative tolerance.

### 2.2 Settlement Boundary Convention
- Cash flows strictly after settlement (`payment_date > settlement_date`) are included in Dirty Price (standard ISDA / QuantLib `includeSettlementDateFlows = False` convention).
- When `settlement_date == maturity_date`, zero future cash flows remain: `dirty_price = 0`, `accrued_interest = 0`, `clean_price = 0`, `duration = 0`, `convexity = 0`, `dv01 = 0`.
- When `settlement_date == coupon_payment_date`, accrued interest for the new period starting on `settlement_date` is `0`, and future coupons exclude the coupon paid on `settlement_date`.

### 2.3 Day-Count Conventions (Explicit, Non-Fallback)
1. **ACT/ACT ISDA**: Splits `[d1, d2)` across calendar years; each slice contributes `days_in_slice / (366 if is_leap(year) else 365)`.
2. **ACT/ACT ICMA**: Requires coupon period bounds `(ref_start, ref_end)` and `frequency > 0`. Regular period fraction = `days(d1, d2) / (frequency * days(ref_start, ref_end))`. Stub periods use notional regular reference periods anchored from maturity (backward) or issue (forward). Insufficient schedule info raises an explicit `ConventionError` (never falls back silently).
3. **ACT/360**: `(d2 - d1).days / 360`.
4. **ACT/365 Fixed**: `(d2 - d1).days / 365`.
5. **30/360 US (SIA Bond Basis)**: Applies Feb end-of-month rules when `d1` is last day of February (adjusting `D1=30`, and `D2=30` if `d2` is also last day of February), then `D2=30` if `D2==31` and `D1 in (30,31)`, then `D1=30` if `D1==31`. Formula: `((Y2-Y1)*360 + (M2-M1)*30 + (D2-D1)) / 360`.
6. **30E/360 (Eurobond Basis)**: `D1 = 30 if D1 == 31 else D1`, `D2 = 30 if D2 == 31 else D2`. Same numerator over 360.

### 2.4 Business-Day Conventions & Calendars
- `UNADJUSTED`: Dates remain on scheduled calendar dates.
- `FOLLOWING`: Move weekend/holiday forward to next business day.
- `MODIFIED_FOLLOWING`: Move forward unless it crosses into next month, then move backward.
- `PRECEDING`: Move backward to previous business day.
- Deterministic built-in calendars: `NONE` (calendar days), `WEEKEND_ONLY`, `US_SIFMA` (fixed + observed US bond holidays), `INDIA_NSE` (major fixed national holidays + weekends), `TARGET` (fixed EU holidays + weekends), plus user-supplied custom holidays.
- Accrual dates may be adjusted or unadjusted independently of payment dates via `adjust_accrual_dates` (default `False` for standard fixed-rate corporate/sovereign schedules where payment dates shift by `business_day_convention` while accrual periods stay unadjusted).

### 2.5 Schedule Generation & Stubs
- Default backward generation from `maturity_date` to `issue_date` (or `first_coupon_date` / `last_coupon_date` if explicitly provided).
- End-of-month (`EOM`) preservation when `issue_date` or `maturity_date` falls on month-end (configurable via `end_of_month`).
- Supports short/long first stub (via `first_coupon_date`) and short/long last stub (via `last_coupon_date`).
- Amortization schedule validated so `sum(amortization_principals) + final_redemption_principal == face_value` (or `redemption_value` scaling explicitly reconciled).

### 2.6 Discounting, Risk & YTM
- Periodic discounting with compounding frequency `m` (defaults to `coupon_frequency`, or `2` for zero-coupon bonds unless overridden):
  - `DF(t) = (1 + y / m)^(-m * t)`
  - `Dirty Price = sum(CF_i * DF(t_i))`
- Continuous discounting:
  - `DF(t) = exp(-y * t)`
- Discounting time `t_i` from `settlement_date` to `payment_date_i`:
  - For `ACT/ACT ICMA`, uses exact ICMA period fractions `w + (i - 1) / m` across regular coupon periods (matching street-convention pricing).
  - For other conventions, uses `year_fraction(settlement_date, payment_date_i)`.
- `Clean Price = Dirty Price - Accrued Interest`
- `Macaulay Duration = sum(t_i * PV_i) / Dirty Price`
- `Modified Duration`: `D_mac / (1 + y / m)` (periodic) or `D_mac` (continuous).
- `Convexity`: `sum(PV_i * t_i * (t_i + 1/m)) / (Dirty Price * (1 + y/m)^2)` (periodic) or `sum(PV_i * t_i^2) / Dirty Price` (continuous).
- `DV01`: Central finite difference `(P(y - 0.0001) - P(y + 0.0001)) / 2` (with cross-check against `D_mod * P * 0.0001`).
- `YTM`: Bracketed Brent's method (`scipy.optimize.brentq`) solving `DirtyPrice(y) - (CleanPrice + AccruedInterest) = 0` on `y in (-m + 1e-6, y_max]`, failing explicitly on non-convergence or non-positive price.

### 2.7 Price Elasticity of Demand (Distinct Module)
- Constant-elasticity demand model: `Q(P) = Q0 * (P / P0)^(-epsilon)` with `P0 > 0, P > 0, Q0 > 0, epsilon >= 0`.
- Computes `%ΔP`, `%ΔQ`, implied point/arc elasticity, revenue/notional `P * Q(P)`, and classification (`ELASTIC`, `UNIT_ELASTIC`, `INELASTIC`, `PERFECTLY_INELASTIC`).
- Strictly decoupled from theoretical DCF fair value.

## 3. Requirements Checklist
- [ ] Phase 1: Architecture, conventions, checklist, git & Python 3.12 setup
- [ ] Phase 2: Financial core (`core`, `conventions`, `cashflows`, `market_data`, `pricing`, `elasticity`) + unit/invariant/edge tests
- [ ] Phase 3: Batch engine (`batch`, `analytics`) + parity verification + 100..100k benchmarks
- [ ] Phase 4: FastAPI REST backend (`api`) + integration & concurrency tests
- [ ] Phase 5: React + Vite + TypeScript + Tailwind + Recharts dashboard (`frontend`)
- [ ] Phase 6: Full validation (`pytest`, Hypothesis invariants, concurrency, benchmarks)
- [ ] Phase 7: `README.md`, `SUBMISSION.md` (<= 800 words), pinned `Dockerfile`, `Makefile` (`make run`), final verification
