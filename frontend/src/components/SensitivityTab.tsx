import React from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SensitivityResponse } from "../types";

interface Props {
  sensitivity: SensitivityResponse | null;
  onRefresh: () => void;
}

export const SensitivityTab: React.FC<Props> = ({ sensitivity, onRefresh }) => {
  const chartData =
    sensitivity?.points.map((pt) => ({
      shift: `${pt.shift_bps > 0 ? "+" : ""}${pt.shift_bps} bps`,
      Actual: Number(pt.actual_dirty_price.toFixed(4)),
      DurationOnly: Number(pt.duration_approx_dirty.toFixed(4)),
      ConvexityAdj: Number(pt.convexity_approx_dirty.toFixed(4)),
    })) ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Yield Sensitivity & Convexity Profile</h2>
          <p className="text-xs text-slate-400">
            Compares exact DCF repricing against first-order Modified Duration and second-order Duration + Convexity approximations.
          </p>
        </div>
        <button
          onClick={onRefresh}
          className="rounded-lg bg-cyan-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500"
        >
          Recompute Sensitivity Ladder
        </button>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
              <XAxis dataKey="shift" stroke="#94a3b8" fontSize={11} />
              <YAxis stroke="#94a3b8" fontSize={11} domain={["auto", "auto"]} />
              <Tooltip
                contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
              />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line
                type="monotone"
                dataKey="Actual"
                name="Actual Repriced (DCF)"
                stroke="#10b981"
                strokeWidth={2.5}
              />
              <Line
                type="monotone"
                dataKey="ConvexityAdj"
                name="Convexity-Adjusted Taylor"
                stroke="#38bdf8"
                strokeWidth={2}
                strokeDasharray="5 5"
              />
              <Line
                type="monotone"
                dataKey="DurationOnly"
                name="Duration Linear Approx"
                stroke="#f59e0b"
                strokeWidth={1.8}
                strokeDasharray="3 3"
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {sensitivity && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Yield Shift (bps)</th>
                  <th className="py-2 pr-4">Scenario Yield</th>
                  <th className="py-2 pr-4">Actual Dirty Price</th>
                  <th className="py-2 pr-4">Actual Clean Price</th>
                  <th className="py-2 pr-4">Duration Approx</th>
                  <th className="py-2">Convexity Approx</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {sensitivity.points.map((pt) => (
                  <tr key={pt.shift_bps}>
                    <td className="py-2 pr-4 text-slate-300">
                      {pt.shift_bps > 0 ? `+${pt.shift_bps}` : pt.shift_bps}
                    </td>
                    <td className="py-2 pr-4">{(pt.yield_rate * 100).toFixed(3)}%</td>
                    <td className="py-2 pr-4 text-emerald-400">{pt.actual_dirty_price.toFixed(4)}</td>
                    <td className="py-2 pr-4">{pt.actual_clean_price.toFixed(4)}</td>
                    <td className="py-2 pr-4 text-amber-400">{pt.duration_approx_dirty.toFixed(4)}</td>
                    <td className="py-2 text-cyan-400">{pt.convexity_approx_dirty.toFixed(4)}</td>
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
