# Development & AI Assistance Audit Log

This log records architectural decisions, technical issues encountered during implementation, and genuine instances where AI-assisted drafts had subtle flaws that were diagnosed and corrected.

## Architectural Decisions
- **Python 3.12 + Decimal Reference vs. NumPy Vectorized Batch**: Separated `src/pricing/reference.py` (exact `Decimal` arithmetic) from `src/batch/vectorized.py` (`float64` NumPy) to preserve audit-grade precision while achieving high batch throughput, validated via automated parity tests (`tol = 1e-8`).
- **Explicit Settlement Boundary**: Adopted strict `payment_date > settlement_date` cash-flow filtering (matching ISDA/QuantLib `includeSettlementDateFlows=False`) so maturity-date settlement deterministically yields zero remaining PV and zero accrued interest.

## Issue & Diagnosis Log

### 1. Accrued Interest Boundary Bug in Single-Pass Fast Schedule Extractor
- **Symptom**: Running `tests/unit/test_batch_parity.py` on `SYNTH-USD-00001` failed with `clean_price` mismatch (`89.71038` in vectorized NumPy vs `94.13038` in Decimal reference) even though `dirty_price` matched identically (`94.13038`).
- **Root Cause**: In `src/batch/vectorized.py`, the single-pass period loop combined `acc_start <= settlement_date < acc_end` with the weekend-settlement fallback `or acc_start <= settlement_date <= pay_date` in one `if` condition. When `settlement_date` fell exactly on a coupon date (`settlement_date == prev.acc_end == prev.pay_date == next.acc_start`), the prior period matched `settlement_date <= pay_date` before the loop reached the next period, falsely accruing a full coupon period (`4.42`) instead of `0.0`.
- **Fix**: Split the check so `acc_start <= settlement_date < acc_end` is evaluated strictly for active periods, and the weekend-payment fallback only triggers when `acc_end <= settlement_date < pay_date` (strictly before `pay_date`). Verified via full parity across all 60 synthetic multi-convention bonds.

### 2. Profiling-Driven Elimination of $O(P^2)$ ICMA Period Walks & `calendar.monthrange` Overhead
- **Symptom**: Initial batch benchmark showed only ~1,090 bonds/s on 1,000 bonds despite NumPy matrix vectorization.
- **Diagnosis**: `cProfile` on 500 bonds revealed 97.2% of runtime (`0.451s` of `0.464s`) was spent in Python schedule extraction, specifically `73,016` `add_months` calls (an $O(P^2)$ backward ICMA period walk per cash flow) and `74,792` `calendar.monthrange()` calls (which allocate `calendar.Weekday` enums unnecessarily).
- **Fix**: Replaced `calendar.monthrange()` in `days_in_month` with a constant tuple + leap check, and changed ICMA discounting-time computation in `src/batch/vectorized.py` to incremental $O(P)$ period accumulation (`prev_icma_t + dt`). Re-verified exact parity against the Decimal reference engine.
