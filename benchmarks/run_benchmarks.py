"""Reproducible multi-scale benchmark suite (100 to 100,000 bonds)."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import time
import tracemalloc
from typing import Any

import numpy as np
import pandas as pd
import psutil
import scipy

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.batch.vectorized import (
    price_batch_reference,
    price_batch_scalar_loop,
    price_batch_vectorized,
)
from src.market_data.synthetic import generate_synthetic_snapshot


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = rank - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _measure_fn(fn: Any, bonds: list[Any], repeats: int, **kwargs: Any) -> dict[str, Any]:
    # Warm-up run
    warmup_slice = bonds[: min(len(bonds), 50)]
    fn(warmup_slice, **kwargs)

    # Pure unbiased timing pass (no tracemalloc overhead)
    durations_ms: list[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        report = fn(bonds, **kwargs)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        durations_ms.append(elapsed_ms)

    # Dedicated single memory-measurement pass on bounded slice if huge
    mem_slice = bonds[: min(len(bonds), 10000)]
    proc = psutil.Process(os.getpid())
    rss_before = proc.memory_info().rss
    tracemalloc.start()
    fn(mem_slice, **kwargs)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after = proc.memory_info().rss
    scale_factor = len(bonds) / len(mem_slice)
    peak_mem_mb = max((peak_bytes * scale_factor) / (1024 * 1024), max(0, rss_after - rss_before) / (1024 * 1024))

    sorted_d = sorted(durations_ms)
    mean_ms = statistics.mean(durations_ms)
    n = len(bonds)
    return {
        "scale": n,
        "repeats": repeats,
        "succeeded": report.succeeded,
        "failed": report.failed,
        "mean_ms": round(mean_ms, 4),
        "p50_ms": round(_percentile(sorted_d, 50), 4),
        "p95_ms": round(_percentile(sorted_d, 95), 4),
        "p99_ms": round(_percentile(sorted_d, 99), 4),
        "per_bond_us": round((mean_ms * 1000.0) / n, 4),
        "throughput_bonds_per_sec": round(n / (mean_ms / 1000.0), 2) if mean_ms > 0 else 0.0,
        "peak_traced_memory_mb": round(peak_mem_mb, 3),
    }


def run_benchmark_suite(
    scales: tuple[int, ...] = (100, 1000, 10000, 100000),
    output_dir: Path = ROOT / "benchmarks" / "results",
) -> dict[str, Any]:
    """Execute reproducible benchmarks across reference, scalar-loop, and vectorized engines."""
    output_dir.mkdir(parents=True, exist_ok=True)
    vm = psutil.virtual_memory()
    env_info = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "os": platform.platform(),
        "python_version": platform.python_version(),
        "processor": platform.processor() or "unknown",
        "cpu_cores_logical": os.cpu_count(),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "dependencies": {
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "scipy": scipy.__version__,
        },
        "batch_size": 10000,
    }

    entries: list[dict[str, Any]] = []
    for scale in scales:
        snap = generate_synthetic_snapshot(count=scale, seed=42)
        bonds = [q.to_term_sheet() for q in snap.quotes]
        repeats = 5 if scale <= 1000 else (3 if scale <= 10000 else 2)

        print(f"[benchmark] running scale={scale}...", flush=True)
        # Reference Decimal engine runs up to 1,000 bonds (10k/100k skipped to keep suite fast & reproducible)
        ref_stats = (
            _measure_fn(price_batch_reference, bonds, repeats=max(2, repeats - 1))
            if scale <= 1000
            else None
        )
        scalar_stats = _measure_fn(price_batch_scalar_loop, bonds, repeats=repeats)
        vec_stats = _measure_fn(price_batch_vectorized, bonds, repeats=repeats, batch_size=10000)
        print(
            f"[benchmark] scale={scale} done: vec={vec_stats['mean_ms']}ms "
            f"({vec_stats['throughput_bonds_per_sec']} bonds/s)",
            flush=True,
        )

        speedup_vs_ref = (
            round(ref_stats["mean_ms"] / vec_stats["mean_ms"], 2)
            if ref_stats and vec_stats["mean_ms"] > 0
            else None
        )
        speedup_vs_scalar = (
            round(scalar_stats["mean_ms"] / vec_stats["mean_ms"], 2)
            if vec_stats["mean_ms"] > 0
            else None
        )

        entries.append(
            {
                "scale": scale,
                "reference_decimal": ref_stats,
                "batch_scalar_float": scalar_stats,
                "vectorized_numpy": vec_stats,
                "speedup_vectorized_vs_reference": speedup_vs_ref,
                "speedup_vectorized_vs_scalar": speedup_vs_scalar,
            }
        )

    report = {"environment": env_info, "benchmarks": entries}

    json_path = output_dir / "latest_benchmark.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    csv_path = output_dir / "latest_benchmark.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "scale",
                "engine_mode",
                "mean_ms",
                "p50_ms",
                "p95_ms",
                "p99_ms",
                "per_bond_us",
                "throughput_bonds_per_sec",
                "peak_traced_memory_mb",
            ]
        )
        for item in entries:
            for mode in ("reference_decimal", "batch_scalar_float", "vectorized_numpy"):
                st = item[mode]
                if st is None:
                    continue
                writer.writerow(
                    [
                        item["scale"],
                        mode,
                        st["mean_ms"],
                        st["p50_ms"],
                        st["p95_ms"],
                        st["p99_ms"],
                        st["per_bond_us"],
                        st["throughput_bonds_per_sec"],
                        st["peak_traced_memory_mb"],
                    ]
                )

    return report


if __name__ == "__main__":
    result = run_benchmark_suite()
    print(json.dumps(result, indent=2))
