import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { AnalyticsSummary, BenchmarkReportResponse } from "../types";

interface Props {
  summary: AnalyticsSummary | null;
  benchmarks: BenchmarkReportResponse | null;
  yieldCurves: Array<{
    curve_name: string;
    currency: string;
    tenor_years: number;
    yield_rate: number;
  }>;
  onRefresh: () => void;
}

const MetricCard: React.FC<{ label: string; value: string; sub?: string; accent?: string }> = ({
  label,
  value,
  sub,
  accent = "text-slate-100",
}) => (
  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 shadow-sm">
    <div className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</div>
    <div className={`mt-1.5 font-mono text-2xl font-semibold ${accent}`}>{value}</div>
    {sub && <div className="mt-1 text-xs text-slate-500">{sub}</div>}
  </div>
);

export const OverviewTab: React.FC<Props> = ({ summary, benchmarks, yieldCurves, onRefresh }) => {
  const ps = summary?.portfolio_summary ?? {};
  const benchRows =
    benchmarks?.report?.benchmarks.map((b) => ({
      scale: `${b.scale.toLocaleString()} bonds`,
      Reference: b.reference_decimal?.throughput_bonds_per_sec ?? 0,
      Scalar: b.batch_scalar_float.throughput_bonds_per_sec,
      Vectorized: b.vectorized_numpy.throughput_bonds_per_sec,
    })) ?? [];

  // Pivot yield curves by tenor for multi-currency curve plot
  const tenors = Array.from(new Set(yieldCurves.map((c) => c.tenor_years))).sort((a, b) => a - b);
  const curveData = tenors.map((t) => {
    const row: Record<string, number | string> = { tenor: `${t}Y` };
    for (const pt of yieldCurves) {
      if (pt.tenor_years === t) {
        row[pt.curve_name] = Number((pt.yield_rate * 100).toFixed(3));
      }
    }
    return row;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Portfolio & Engine Telemetry</h2>
          <p className="text-xs text-slate-400">
            Live metrics derived strictly from executed pricing & batch runs (synthetic sample portfolio initialized at boot).
          </p>
        </div>
        <button
          onClick={onRefresh}
          className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700"
        >
          Refresh Telemetry
        </button>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <MetricCard
          label="Total Bonds Processed"
          value={(summary?.total_bonds_processed ?? 0).toLocaleString()}
          sub={`${summary?.total_batch_runs ?? 0} batch runs`}
          accent="text-cyan-400"
        />
        <MetricCard
          label="Avg Clean Price"
          value={ps.avg_clean_price !== undefined ? ps.avg_clean_price.toFixed(4) : "—"}
          sub={`Dirty Avg: ${ps.avg_dirty_price !== undefined ? ps.avg_dirty_price.toFixed(4) : "—"}`}
        />
        <MetricCard
          label="Avg Market Yield"
          value={ps.avg_yield !== undefined ? `${(ps.avg_yield * 100).toFixed(3)}%` : "—"}
          sub="Sample portfolio mean"
          accent="text-emerald-400"
        />
        <MetricCard
          label="Batch Throughput"
          value={
            summary?.last_batch_throughput_bonds_per_sec
              ? `${summary.last_batch_throughput_bonds_per_sec.toLocaleString()} /s`
              : "—"
          }
          sub={`Last batch: ${summary?.last_batch_elapsed_ms?.toFixed(2) ?? "—"} ms`}
          accent="text-amber-400"
        />
        <MetricCard
          label="Avg Mod. Duration"
          value={ps.avg_modified_duration !== undefined ? `${ps.avg_modified_duration.toFixed(4)} yrs` : "—"}
          sub={`Macaulay: ${ps.avg_macaulay_duration !== undefined ? ps.avg_macaulay_duration.toFixed(4) : "—"}`}
        />
        <MetricCard
          label="Avg Convexity"
          value={ps.avg_convexity !== undefined ? ps.avg_convexity.toFixed(3) : "—"}
          sub="Second-order curvature"
        />
        <MetricCard
          label="Avg DV01"
          value={ps.avg_dv01 !== undefined ? ps.avg_dv01.toFixed(4) : "—"}
          sub="Per 1 bp parallel shift"
        />
        <MetricCard
          label="Latency (P50 / P95 / P99)"
          value={`${summary?.p50_latency_ms?.toFixed(2) ?? 0} ms`}
          sub={`P95: ${summary?.p95_latency_ms?.toFixed(2) ?? 0} ms · P99: ${summary?.p99_latency_ms?.toFixed(2) ?? 0} ms`}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <h3 className="text-sm font-semibold text-slate-200">
            Empirical Throughput Comparison (Bonds / sec)
          </h3>
          <p className="mb-4 text-xs text-slate-400">
            Measured from benchmarks/results/latest_benchmark.json across engine implementations.
          </p>
          {benchRows.length > 0 ? (
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={benchRows}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="scale" stroke="#94a3b8" fontSize={11} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Reference" name="Reference (Decimal)" fill="#64748b" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Scalar" name="Scalar Float" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Vectorized" name="Vectorized NumPy" fill="#10b981" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="flex h-72 items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
              Run `make benchmark` to populate empirical scale comparison results.
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">Benchmark Sovereign Curves (%)</h3>
            <span className="rounded bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-amber-400">
              Synthetic Data
            </span>
          </div>
          <p className="mb-4 text-xs text-slate-400">
            Deterministic multi-currency yield curves (USD, INR, EUR) for reproducible valuation.
          </p>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={curveData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="tenor" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} domain={["auto", "auto"]} />
                <Tooltip
                  contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Line type="monotone" dataKey="US_GOVT_SYNTH" stroke="#38bdf8" strokeWidth={2} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="IN_GSEC_SYNTH" stroke="#f59e0b" strokeWidth={2} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="EU_BUND_SYNTH" stroke="#10b981" strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {benchmarks?.available && benchmarks.report && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-200">Reproducible Benchmark Telemetry</h3>
            <span className="font-mono text-[11px] text-slate-400">
              Python {benchmarks.report.environment.python_version} · {benchmarks.report.environment.cpu_cores_logical} cores · {benchmarks.report.environment.ram_total_gb} GB RAM
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Scale</th>
                  <th className="py-2 pr-4">Engine</th>
                  <th className="py-2 pr-4">Mean (ms)</th>
                  <th className="py-2 pr-4">P50 (ms)</th>
                  <th className="py-2 pr-4">P95 (ms)</th>
                  <th className="py-2 pr-4">P99 (ms)</th>
                  <th className="py-2 pr-4">Throughput (bonds/s)</th>
                  <th className="py-2">Peak Mem (MB)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {benchmarks.report.benchmarks.map((row) => (
                  <React.Fragment key={row.scale}>
                    {row.reference_decimal && (
                      <tr>
                        <td className="py-2 pr-4 text-slate-300">{row.scale.toLocaleString()}</td>
                        <td className="py-2 pr-4 text-slate-400">reference_decimal</td>
                        <td className="py-2 pr-4">{row.reference_decimal.mean_ms}</td>
                        <td className="py-2 pr-4">{row.reference_decimal.p50_ms}</td>
                        <td className="py-2 pr-4">{row.reference_decimal.p95_ms}</td>
                        <td className="py-2 pr-4">{row.reference_decimal.p99_ms}</td>
                        <td className="py-2 pr-4">{row.reference_decimal.throughput_bonds_per_sec.toLocaleString()}</td>
                        <td className="py-2">{row.reference_decimal.peak_traced_memory_mb}</td>
                      </tr>
                    )}
                    <tr>
                      <td className="py-2 pr-4 text-slate-300">{row.scale.toLocaleString()}</td>
                      <td className="py-2 pr-4 text-emerald-400">vectorized_numpy</td>
                      <td className="py-2 pr-4">{row.vectorized_numpy.mean_ms}</td>
                      <td className="py-2 pr-4">{row.vectorized_numpy.p50_ms}</td>
                      <td className="py-2 pr-4">{row.vectorized_numpy.p95_ms}</td>
                      <td className="py-2 pr-4">{row.vectorized_numpy.p99_ms}</td>
                      <td className="py-2 pr-4 text-emerald-300">
                        {row.vectorized_numpy.throughput_bonds_per_sec.toLocaleString()}
                      </td>
                      <td className="py-2">{row.vectorized_numpy.peak_traced_memory_mb}</td>
                    </tr>
                  </React.Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
