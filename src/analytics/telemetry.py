"""Portfolio analytics aggregation and live performance telemetry store."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import mean
import threading
from typing import Any, Optional

from src.batch.vectorized import BatchExecutionReport, BatchItemResult


@dataclass
class EngineTelemetry:
    """Thread-safe runtime telemetry populated from real pricing & batch executions."""

    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    total_bonds_processed: int = 0
    total_batch_runs: int = 0
    last_batch_throughput: float = 0.0
    last_batch_elapsed_ms: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)
    last_summary: dict[str, Any] = field(default_factory=dict)

    def record_single(self, elapsed_ms: float, result_dict: dict[str, Any]) -> None:
        with self._lock:
            self.total_bonds_processed += 1
            self.latencies_ms.append(elapsed_ms)
            if len(self.latencies_ms) > 5000:
                self.latencies_ms = self.latencies_ms[-5000:]

    def record_batch(self, report: BatchExecutionReport) -> dict[str, Any]:
        ok_items = [r for r in report.results if r.status == "ok"]
        summary = summarize_batch_results(ok_items, report)
        with self._lock:
            self.total_bonds_processed += report.succeeded
            self.total_batch_runs += 1
            self.last_batch_throughput = report.throughput_bonds_per_sec
            self.last_batch_elapsed_ms = report.elapsed_ms
            self.latencies_ms.append(report.elapsed_ms)
            if len(self.latencies_ms) > 5000:
                self.latencies_ms = self.latencies_ms[-5000:]
            self.last_summary = summary
        return summary

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            sorted_lats = sorted(self.latencies_ms)
            return {
                "total_bonds_processed": self.total_bonds_processed,
                "total_batch_runs": self.total_batch_runs,
                "last_batch_throughput_bonds_per_sec": round(self.last_batch_throughput, 2),
                "last_batch_elapsed_ms": round(self.last_batch_elapsed_ms, 4),
                "avg_execution_ms": round(mean(sorted_lats), 4) if sorted_lats else 0.0,
                "p50_latency_ms": round(_percentile(sorted_lats, 50), 4),
                "p95_latency_ms": round(_percentile(sorted_lats, 95), 4),
                "p99_latency_ms": round(_percentile(sorted_lats, 99), 4),
                "portfolio_summary": self.last_summary,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }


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


def summarize_batch_results(
    ok_items: list[BatchItemResult],
    report: BatchExecutionReport,
) -> dict[str, Any]:
    """Compute portfolio summary metrics over successful batch records."""
    if not ok_items:
        return {
            "total_bonds": report.total_records,
            "succeeded": 0,
            "failed": report.failed,
            "avg_clean_price": 0.0,
            "avg_dirty_price": 0.0,
            "avg_yield": 0.0,
            "avg_macaulay_duration": 0.0,
            "avg_modified_duration": 0.0,
            "avg_convexity": 0.0,
            "avg_dv01": 0.0,
            "elapsed_ms": round(report.elapsed_ms, 4),
            "throughput_bonds_per_sec": round(report.throughput_bonds_per_sec, 2),
        }

    return {
        "total_bonds": report.total_records,
        "succeeded": report.succeeded,
        "failed": report.failed,
        "avg_clean_price": round(mean(r.clean_price or 0.0 for r in ok_items), 6),
        "avg_dirty_price": round(mean(r.dirty_price or 0.0 for r in ok_items), 6),
        "avg_yield": round(mean(r.yield_used or 0.0 for r in ok_items), 6),
        "avg_macaulay_duration": round(mean(r.macaulay_duration or 0.0 for r in ok_items), 6),
        "avg_modified_duration": round(mean(r.modified_duration or 0.0 for r in ok_items), 6),
        "avg_convexity": round(mean(r.convexity or 0.0 for r in ok_items), 6),
        "avg_dv01": round(mean(r.dv01 or 0.0 for r in ok_items), 6),
        "elapsed_ms": round(report.elapsed_ms, 4),
        "throughput_bonds_per_sec": round(report.throughput_bonds_per_sec, 2),
    }


def load_latest_benchmark_report(benchmarks_dir: str | Path = "benchmarks/results") -> Optional[dict[str, Any]]:
    """Read latest real benchmark JSON file from disk if present."""
    path = Path(benchmarks_dir) / "latest_benchmark.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
