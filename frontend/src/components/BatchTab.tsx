import React, { useState } from "react";
import { api } from "../api";
import type { BatchPriceResponse } from "../types";

export const BatchTab: React.FC<{ onBatchCompleted: () => void }> = ({ onBatchCompleted }) => {
  const [report, setReport] = useState<BatchPriceResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<"all" | "ok" | "error">("all");

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.batchPriceCsv(file);
      setReport(res);
      onBatchCompleted();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV batch processing failed");
    } finally {
      setLoading(false);
    }
  };

  const handleRunSyntheticBatch = async () => {
    setLoading(true);
    setError(null);
    try {
      const mkt = await api.marketData(250);
      // Inject one intentionally malformed record to demonstrate fault isolation
      const mixed = [
        ...mkt.quotes,
        {
          bond_id: "MALFORMED-SAMPLE-ROW",
          currency: "USD",
          face_value: "-1000",
          coupon_rate: "0.05",
          coupon_frequency: 2,
          issue_date: "2025-01-01",
          maturity_date: "2030-01-01",
          settlement_date: "2026-01-01",
          day_count: "ACT/ACT_ICMA",
          market_yield: "0.05",
        },
      ];
      const res = await api.batchPrice(mixed, "vectorized");
      setReport(res);
      onBatchCompleted();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Batch pricing failed");
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadCsv = () => {
    if (!report) return;
    const headers = [
      "index",
      "bond_id",
      "status",
      "currency",
      "clean_price",
      "dirty_price",
      "accrued_interest",
      "yield_used",
      "macaulay_duration",
      "modified_duration",
      "convexity",
      "dv01",
      "error",
    ];
    const lines = [
      headers.join(","),
      ...report.results.map((r) =>
        [
          r.index,
          r.bond_id,
          r.status,
          r.currency ?? "",
          r.clean_price ?? "",
          r.dirty_price ?? "",
          r.accrued_interest ?? "",
          r.yield_used ?? "",
          r.macaulay_duration ?? "",
          r.modified_duration ?? "",
          r.convexity ?? "",
          r.dv01 ?? "",
          JSON.stringify(r.error ?? ""),
        ].join(",")
      ),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `batch_pricing_${report.request_id.slice(0, 8)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const rows =
    report?.results.filter((r) => (filterStatus === "all" ? true : r.status === filterStatus)) ?? [];

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">
              High-Throughput Batch Processor (Vectorized NumPy)
            </h2>
            <p className="text-xs text-slate-400">
              Upload a CSV portfolio or run a 251-bond synthetic mixed batch with per-record validation and fault isolation.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="cursor-pointer rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700">
              <span>{loading ? "Processing..." : "Upload CSV"}</span>
              <input type="file" accept=".csv" className="hidden" onChange={handleFileUpload} disabled={loading} />
            </label>
            <button
              onClick={handleRunSyntheticBatch}
              disabled={loading}
              className="rounded-lg bg-cyan-600 px-4 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              Run 251-Bond Demo Batch
            </button>
            {report && (
              <button
                onClick={handleDownloadCsv}
                className="rounded-lg border border-emerald-600/50 bg-emerald-950/40 px-3.5 py-2 text-xs font-medium text-emerald-300 hover:bg-emerald-900/40"
              >
                Download Results CSV
              </button>
            )}
          </div>
        </div>

        {error && (
          <div className="mt-4 rounded-lg border border-rose-500/40 bg-rose-950/50 p-3 text-xs text-rose-300">
            {error}
          </div>
        )}

        {report && (
          <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="text-[11px] text-slate-400">Total Records</div>
              <div className="font-mono text-lg font-bold text-slate-100">{report.total_records}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="text-[11px] text-slate-400">Succeeded</div>
              <div className="font-mono text-lg font-bold text-emerald-400">{report.succeeded}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="text-[11px] text-slate-400">Isolated Failures</div>
              <div className="font-mono text-lg font-bold text-rose-400">{report.failed}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="text-[11px] text-slate-400">Elapsed</div>
              <div className="font-mono text-lg font-bold text-cyan-400">
                {report.elapsed_ms.toFixed(2)} ms
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
              <div className="text-[11px] text-slate-400">Throughput</div>
              <div className="font-mono text-lg font-bold text-amber-400">
                {report.throughput_bonds_per_sec.toLocaleString()} /s
              </div>
            </div>
          </div>
        )}
      </div>

      {report && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">Batch Valuation Output</h3>
            <div className="flex gap-1.5 text-xs">
              {(["all", "ok", "error"] as const).map((st) => (
                <button
                  key={st}
                  onClick={() => setFilterStatus(st)}
                  className={`rounded px-2.5 py-1 capitalize ${
                    filterStatus === st
                      ? "bg-cyan-600 text-white"
                      : "bg-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>
          <div className="max-h-96 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-slate-900 text-slate-400">
                <tr className="border-b border-slate-800">
                  <th className="py-2 pr-3">#</th>
                  <th className="py-2 pr-3">Bond ID</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Clean</th>
                  <th className="py-2 pr-3">Dirty</th>
                  <th className="py-2 pr-3">Accrued</th>
                  <th className="py-2 pr-3">Mod Dur</th>
                  <th className="py-2 pr-3">DV01</th>
                  <th className="py-2">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {rows.slice(0, 200).map((r) => (
                  <tr key={`${r.index}-${r.bond_id}`}>
                    <td className="py-1.5 pr-3 text-slate-500">{r.index}</td>
                    <td className="py-1.5 pr-3">{r.bond_id}</td>
                    <td className="py-1.5 pr-3">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          r.status === "ok"
                            ? "bg-emerald-500/15 text-emerald-400"
                            : "bg-rose-500/15 text-rose-400"
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="py-1.5 pr-3 text-cyan-300">{r.clean_price?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5 pr-3">{r.dirty_price?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5 pr-3">{r.accrued_interest?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5 pr-3">{r.modified_duration?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5 pr-3">{r.dv01?.toFixed(4) ?? "—"}</td>
                    <td className="py-1.5 text-rose-300">{r.error ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
