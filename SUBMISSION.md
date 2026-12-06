**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** Kratika Jain
**Institution & Roll Identifier:** Vellore Institute of Technology,Vellore|23BBS0149
**GitHub Repository Link:** [https://github.com/kratikajain143/High-Precision-Bond-Pricing-Engine.git]
**Target Commit Hash:** [Exact 7-to-40 Character Commit SHA]

## 1. Problem Definition
Fixed-income valuation requires exact adherence to term-sheet conventions, day-count arithmetic, irregular stub schedules, and point-in-time market data hygiene at high batch throughput. Unlike textbook calculators, a production engine must enforce mathematical invariants, isolate malformed records, solve YTM robustly, and separate investor price elasticity of demand from theoretical fair value.

## 2. Solution Approach with Use Case
**Treasury & Fixed-Income Desk Workflow:**
1. **Ingest & Validate:** Load CSV/JSON snapshots or deterministic synthetic data (`is_synthetic=true`), rejecting duplicates, missing fields, stale quotes, and future-timestamp leakage.
2. **Schedule & Price:** Generate coupon/amortization schedules with calendar adjustments and compute Decimal DCF prices, accrued interest, durations, convexity, DV01, and Brent/Newton YTM.
3. **Shock & Demand Analysis:** Compare yield sensitivity ladders against Taylor approximations and simulate investor order-flow elasticity $Q(P)=Q_0(P/P_0)^{-\varepsilon}$.
4. **Batch Execution:** Price heterogeneous CSV portfolios via REST API or dashboard with per-record error isolation and CSV export.

**Key Trade-Off:** Separating a 28-digit `Decimal` reference engine from a `float64` batch engine preserves audit-grade single-bond precision while enabling ~16.6× batch speedup with verified parity.

## 3. User Interface Design
The React + TypeScript + Tailwind + Recharts workbench provides five views: **Overview & Telemetry** (executed KPIs, P50/P95/P99 latencies, benchmark charts, synthetic sovereign curves), **Pricer & Cash Flows** (term-sheet configurator, risk metrics, PV timeline/table), **Yield Sensitivity** (DCF vs. duration/convexity curves), **Demand Elasticity** (shock chart and regime badge, isolated from fair value), and **Batch Processor** (CSV upload, fault-isolated filter, CSV export).

## 4. System Architecture and Technical Approach
The mathematical core (`src/core`, `src/conventions`, `src/cashflows`, `src/pricing`, `src/elasticity`) is independent of FastAPI (`src/api`) and React (`frontend`).
- **Day Counts & Calendars:** `ACT/ACT_ISDA`, `ACT/ACT_ICMA` (notional-period stubs), `ACT/360`, `ACT/365F`, `30/360_US`, and `30E/360`; `NONE`, `WEEKEND_ONLY`, `US_SIFMA`, `INDIA_NSE`, `TARGET` calendars with `UNADJUSTED`, `FOLLOWING`, `MODIFIED_FOLLOWING`, `PRECEDING`. Underspecified ICMA raises `ConventionError`.
- **Pricing & YTM:** Periodic $DF=(1+y/m)^{-mt}$ and continuous $DF=e^{-yt}$ discounting over $t_{\text{pay}}>t_{\text{settle}}$; bracketed `scipy.optimize.brentq` plus Decimal Newton polish for YTM; central-difference DV01.
- **Batch Engine:** Chunked 2D NumPy matrix pricer (`batch_size=10000`) and scalar `float64` streaming baseline preserving deterministic input order.

## 5. Invariants, Concurrency and Edge Conditions
**Enforced Invariants:** Exact determinism; $P_{\text{dirty}} = P_{\text{clean}} + AI$; strict monotonicity ($\partial P/\partial y < 0$); principal reconciliation; zero future-timestamp leakage; batch-to-reference parity ($\le 10^{-4}$ price, $\le 10^{-5}$ duration); inverse demand direction for $\varepsilon > 0$.
**Edge Cases & Concurrency:** Leap-year (`2028-02-29`) and EOM progressions, short/long stubs, amortizing bonds, maturity settlement ($PV=0$), zero/negative/50% yields, zero-coupon ICMA rejection, unachievable YTM errors, and 8-thread concurrent FastAPI tests with mutex-guarded telemetry. All 26 automated test suites (including Hypothesis property tests) pass.

## 6. Empirical Benchmarks and Performance Metrics
Measured on Windows 11, Python 3.12.1, 12 logical AMD64 cores, 15.34 GB RAM (`numpy==2.5.5`, `scipy==1.18.1`, `pandas==3.1.2`), deterministic synthetic mixed-convention portfolios (`seed=42`, `batch_size=10000`, warm-up + repeated timing runs separated from `tracemalloc`):

| Scale | Reference (`Decimal`) | Scalar Float | Vectorized NumPy | Vec vs Ref |
|---|---|---|---|---|
| 100 | 190.39 ms (525/s) | 11.03 ms (9,063/s) | 11.51 ms (8,690/s) | 16.55× |
| 1,000 | 1,923.19 ms (520/s) | 112.74 ms (8,870/s) | 115.75 ms (8,640/s) | 16.62× |
| 10,000 | — | 1,181.57 ms (8,463/s) | 1,277.67 ms (7,827/s) | — |
| 100,000 | — | 12,187.51 ms (8,205/s) | 12,738.31 ms (7,850/s) | — |

At 100k bonds, Vectorized NumPy P50/P95/P99 latencies were 12,738 ms / 12,815 ms / 12,822 ms (127.4 µs/bond).

## 7. Trade-Off Analysis and Scalability Limits
For heterogeneous schedules, 2D NumPy padding (`10000×80`) uses ~102.7 MB/chunk vs. 4.08 MB for scalar streaming and adds ~4% padding overhead (`7,850/s` vs. `8,205/s`), because >90% of time is Python schedule extraction rather than DCF math. At 10× scale (1M bonds), single-process GIL-bound schedule extraction becomes the bottleneck (~125 s). Remediation: shard batches across `ProcessPoolExecutor` workers (12 cores), compile schedule generation in Cython/Rust, and cache schedule templates by `(issue, maturity, freq, calendar)`.

## 8. AI Assistance Audit Log
**Tools Used:** Antigravity (Gemini 4 Hydrogen) for architecture, implementation, and test scaffolding.
**Genuine Bugs & Fixes:**
1. *Accrued interest boundary bug:* In `src/batch/vectorized.py`, combining `acc_start <= settle < acc_end` with `or acc_start <= settle <= pay_date` caused `SYNTH-USD-00001` (settling on a coupon date) to accrue a full coupon (`4.42` vs. `0.0` reference). Caught by parity tests; fixed by isolating `acc_end <= settle < pay_date`.
2. *Profiling bottleneck:* `cProfile` revealed an $O(P^2)$ ICMA period walk and `calendar.monthrange` overhead (1,090 bonds/s). Switching to $O(P)$ incremental accumulation and tuple month-days yielded a 7× speedup.
