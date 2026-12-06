import React, { useState } from "react";
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  Bar,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type { ElasticityResponse } from "../types";

interface Props {
  initialData: ElasticityResponse | null;
}

export const ElasticityTab: React.FC<Props> = ({ initialData }) => {
  const [p0, setP0] = useState("100");
  const [q0, setQ0] = useState("1000");
  const [epsilon, setEpsilon] = useState("1.35");
  const [result, setResult] = useState<ElasticityResponse | null>(initialData);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const active = result ?? initialData;

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await api.elasticity({
        baseline_price: p0,
        baseline_quantity: q0,
        elasticity: epsilon,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute elasticity");
    } finally {
      setLoading(false);
    }
  };

  const chartData =
    active?.scenarios.map((s) => ({
      shock: `${s.price_change_pct > 0 ? "+" : ""}${s.price_change_pct.toFixed(1)}%`,
      Price: Number(s.new_price.toFixed(2)),
      Quantity: Number(s.quantity_demanded.toFixed(2)),
      Revenue: Number(s.notional_revenue.toFixed(2)),
    })) ?? [];

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-amber-500/30 bg-amber-950/20 px-4 py-3 text-xs text-amber-200">
        <strong>Model Separation Guarantee:</strong> Price elasticity of demand models investor order-flow response{" "}
        <span className="font-mono">Q(P) = Q0 · (P / P0)^(-ε)</span> independently of theoretical DCF fair value.
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handleRun}
          className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 lg:col-span-4"
        >
          <h2 className="text-base font-semibold text-slate-100">Demand Model Parameters</h2>
          <div className="space-y-3 text-xs">
            <label className="block space-y-1">
              <span className="text-slate-400">Baseline Bond Price (P0)</span>
              <input
                type="number"
                step="any"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-slate-100"
                value={p0}
                onChange={(e) => setP0(e.target.value)}
              />
            </label>
            <label className="block space-y-1">
              <span className="text-slate-400">Baseline Quantity Demanded (Q0)</span>
              <input
                type="number"
                step="any"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-slate-100"
                value={q0}
                onChange={(e) => setQ0(e.target.value)}
              />
            </label>
            <label className="block space-y-1">
              <span className="text-slate-400">Elasticity Coefficient (ε ≥ 0)</span>
              <input
                type="number"
                step="0.05"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-slate-100"
                value={epsilon}
                onChange={(e) => setEpsilon(e.target.value)}
              />
            </label>
          </div>

          {active && (
            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs">
              <div className="text-slate-400">Regime Classification</div>
              <div className="mt-1 font-mono text-sm font-bold text-cyan-400">
                {active.classification} (ε = {active.elasticity})
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/50 p-2.5 text-xs text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-cyan-600 py-2 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
          >
            {loading ? "Simulating..." : "Run Demand Shock Sweep"}
          </button>
        </form>

        <div className="space-y-5 lg:col-span-8">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h3 className="mb-3 text-sm font-semibold text-slate-200">
              Quantity Demanded & Notional Revenue Response
            </h3>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="shock" stroke="#94a3b8" fontSize={11} />
                  <YAxis yAxisId="left" stroke="#38bdf8" fontSize={11} />
                  <YAxis yAxisId="right" orientation="right" stroke="#10b981" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar yAxisId="left" dataKey="Quantity" name="Quantity Demanded" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                  <Line yAxisId="right" type="monotone" dataKey="Revenue" name="Notional Revenue" stroke="#10b981" strokeWidth={2.5} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {active && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-2 pr-3">Price Shock</th>
                      <th className="py-2 pr-3">New Price</th>
                      <th className="py-2 pr-3">Qty Demanded</th>
                      <th className="py-2 pr-3">% Δ Qty</th>
                      <th className="py-2 pr-3">Arc Elasticity</th>
                      <th className="py-2 pr-3">Notional Rev</th>
                      <th className="py-2">% Δ Rev</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 font-mono">
                    {active.scenarios.map((s) => (
                      <tr key={s.new_price}>
                        <td className="py-1.5 pr-3">
                          {s.price_change_pct > 0 ? `+${s.price_change_pct.toFixed(1)}%` : `${s.price_change_pct.toFixed(1)}%`}
                        </td>
                        <td className="py-1.5 pr-3">{s.new_price.toFixed(2)}</td>
                        <td className="py-1.5 pr-3 text-cyan-300">{s.quantity_demanded.toFixed(2)}</td>
                        <td className="py-1.5 pr-3">{s.quantity_change_pct.toFixed(2)}%</td>
                        <td className="py-1.5 pr-3 text-slate-400">{s.implied_arc_elasticity.toFixed(4)}</td>
                        <td className="py-1.5 pr-3 text-emerald-300">{s.notional_revenue.toFixed(2)}</td>
                        <td className="py-1.5">{s.revenue_change_pct.toFixed(2)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
