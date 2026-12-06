import React, { useState } from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type {
  BondInput,
  BondValuationResponse,
  BusinessDayConvention,
  CompoundingConvention,
  DayCountConvention,
  HolidayCalendarName,
} from "../types";

interface Props {
  bond: BondInput;
  onBondChange: (b: BondInput) => void;
  valuation: BondValuationResponse | null;
  onValuationUpdate: (v: BondValuationResponse) => void;
}

export const CalculatorTab: React.FC<Props> = ({
  bond,
  onBondChange,
  valuation,
  onValuationUpdate,
}) => {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handlePrice = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await api.priceBond(bond);
      onValuationUpdate(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pricing request failed");
    } finally {
      setLoading(false);
    }
  };

  const chartData =
    valuation?.cash_flows.map((cf) => ({
      date: cf.payment_date,
      Coupon: Number(cf.coupon_amount.toFixed(2)),
      Principal: Number(cf.principal_repayment.toFixed(2)),
      PV: Number((cf.present_value ?? 0).toFixed(2)),
    })) ?? [];

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <form
          onSubmit={handlePrice}
          className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 lg:col-span-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-100">Term-Sheet & Conventions</h2>
            <span className="font-mono text-[11px] text-cyan-400">Decimal Reference</span>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="col-span-1 space-y-1">
              <span className="text-slate-400">Bond ID</span>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100"
                value={bond.bond_id}
                onChange={(e) => onBondChange({ ...bond, bond_id: e.target.value })}
              />
            </label>
            <label className="col-span-1 space-y-1">
              <span className="text-slate-400">Currency</span>
              <input
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono uppercase text-slate-100"
                maxLength={3}
                value={bond.currency}
                onChange={(e) => onBondChange({ ...bond, currency: e.target.value.toUpperCase() })}
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">Face Value</span>
              <input
                type="number"
                step="any"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100"
                value={bond.face_value}
                onChange={(e) => onBondChange({ ...bond, face_value: e.target.value })}
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Coupon Rate (dec)</span>
              <input
                type="number"
                step="0.0001"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100"
                value={bond.coupon_rate}
                onChange={(e) => onBondChange({ ...bond, coupon_rate: e.target.value })}
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">Market Yield (dec)</span>
              <input
                type="number"
                step="0.0001"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100"
                value={bond.market_yield ?? ""}
                onChange={(e) => onBondChange({ ...bond, market_yield: e.target.value })}
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Frequency</span>
              <select
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
                value={bond.coupon_frequency}
                onChange={(e) => onBondChange({ ...bond, coupon_frequency: Number(e.target.value) })}
              >
                <option value={0}>Zero Coupon (0)</option>
                <option value={1}>Annual (1)</option>
                <option value={2}>Semiannual (2)</option>
                <option value={4}>Quarterly (4)</option>
                <option value={12}>Monthly (12)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">Issue Date</span>
              <input
                type="date"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-slate-100"
                value={bond.issue_date}
                onChange={(e) => onBondChange({ ...bond, issue_date: e.target.value })}
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Maturity Date</span>
              <input
                type="date"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-slate-100"
                value={bond.maturity_date}
                onChange={(e) => onBondChange({ ...bond, maturity_date: e.target.value })}
              />
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">Settlement Date</span>
              <input
                type="date"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 font-mono text-slate-100"
                value={bond.settlement_date}
                onChange={(e) => onBondChange({ ...bond, settlement_date: e.target.value })}
              />
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Day Count</span>
              <select
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
                value={bond.day_count}
                onChange={(e) =>
                  onBondChange({ ...bond, day_count: e.target.value as DayCountConvention })
                }
              >
                <option value="ACT/ACT_ICMA">ACT/ACT ICMA</option>
                <option value="ACT/ACT_ISDA">ACT/ACT ISDA</option>
                <option value="ACT/365F">ACT/365 Fixed</option>
                <option value="ACT/360">ACT/360</option>
                <option value="30/360_US">30/360 US</option>
                <option value="30E/360">30E/360</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-slate-400">Business Day Rule</span>
              <select
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
                value={bond.business_day_convention}
                onChange={(e) =>
                  onBondChange({
                    ...bond,
                    business_day_convention: e.target.value as BusinessDayConvention,
                  })
                }
              >
                <option value="UNADJUSTED">Unadjusted</option>
                <option value="FOLLOWING">Following</option>
                <option value="MODIFIED_FOLLOWING">Modified Following</option>
                <option value="PRECEDING">Preceding</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-400">Calendar</span>
              <select
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
                value={bond.holiday_calendar}
                onChange={(e) =>
                  onBondChange({
                    ...bond,
                    holiday_calendar: e.target.value as HolidayCalendarName,
                  })
                }
              >
                <option value="NONE">None</option>
                <option value="WEEKEND_ONLY">Weekend Only</option>
                <option value="US_SIFMA">US SIFMA</option>
                <option value="INDIA_NSE">India NSE</option>
                <option value="TARGET">TARGET</option>
              </select>
            </label>

            <label className="col-span-2 space-y-1">
              <span className="text-slate-400">Compounding Convention</span>
              <select
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
                value={bond.compounding}
                onChange={(e) =>
                  onBondChange({ ...bond, compounding: e.target.value as CompoundingConvention })
                }
              >
                <option value="PERIODIC">Periodic (at coupon frequency)</option>
                <option value="CONTINUOUS">Continuous</option>
                <option value="ANNUAL">Annual</option>
              </select>
            </label>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/50 p-2.5 text-xs text-rose-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-lg bg-cyan-600 py-2 text-sm font-semibold text-white transition hover:bg-cyan-500 disabled:opacity-50"
          >
            {loading ? "Pricing..." : "Compute Valuation & Schedule"}
          </button>
        </form>

        <div className="space-y-5 lg:col-span-8">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">Clean Price</div>
              <div className="mt-1 font-mono text-xl font-bold text-cyan-400">
                {valuation ? valuation.clean_price.toFixed(4) : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">Dirty Price</div>
              <div className="mt-1 font-mono text-xl font-bold text-slate-100">
                {valuation ? valuation.dirty_price.toFixed(4) : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">Accrued Interest</div>
              <div className="mt-1 font-mono text-xl font-bold text-amber-400">
                {valuation ? valuation.accrued_interest.toFixed(4) : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">YTM</div>
              <div className="mt-1 font-mono text-xl font-bold text-emerald-400">
                {valuation?.ytm !== null && valuation?.ytm !== undefined
                  ? `${(valuation.ytm * 100).toFixed(4)}%`
                  : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">Macaulay Duration</div>
              <div className="mt-1 font-mono text-lg font-semibold text-slate-200">
                {valuation ? `${valuation.macaulay_duration.toFixed(4)} yrs` : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">Modified Duration</div>
              <div className="mt-1 font-mono text-lg font-semibold text-slate-200">
                {valuation ? `${valuation.modified_duration.toFixed(4)} yrs` : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">Convexity</div>
              <div className="mt-1 font-mono text-lg font-semibold text-slate-200">
                {valuation ? valuation.convexity.toFixed(4) : "—"}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="text-[11px] uppercase text-slate-400">DV01</div>
              <div className="mt-1 font-mono text-lg font-semibold text-slate-200">
                {valuation ? valuation.dv01.toFixed(4) : "—"}
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h3 className="mb-3 text-sm font-semibold text-slate-200">
              Future Cash Flows & Discounted Present Value Timeline
            </h3>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" stroke="#94a3b8" fontSize={10} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: 12 }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Coupon" stackId="cf" fill="#38bdf8" />
                  <Bar dataKey="Principal" stackId="cf" fill="#6366f1" />
                  <Line type="monotone" dataKey="PV" name="Present Value" stroke="#10b981" strokeWidth={2} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {valuation && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <h3 className="mb-3 text-sm font-semibold text-slate-200">
                Discounted Cash-Flow Schedule ({valuation.cash_flows.length} future periods)
              </h3>
              <div className="max-h-64 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-slate-900 text-slate-400">
                    <tr className="border-b border-slate-800">
                      <th className="py-2 pr-3">#</th>
                      <th className="py-2 pr-3">Payment Date</th>
                      <th className="py-2 pr-3">Accrual Period</th>
                      <th className="py-2 pr-3">Year Frac</th>
                      <th className="py-2 pr-3">Coupon</th>
                      <th className="py-2 pr-3">Principal</th>
                      <th className="py-2 pr-3">Disc. Factor</th>
                      <th className="py-2">Present Value</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60 font-mono">
                    {valuation.cash_flows.map((cf) => (
                      <tr key={cf.period_index}>
                        <td className="py-1.5 pr-3 text-slate-400">{cf.period_index}</td>
                        <td className="py-1.5 pr-3">{cf.payment_date}</td>
                        <td className="py-1.5 pr-3 text-slate-400">
                          {cf.accrual_start} → {cf.accrual_end}
                        </td>
                        <td className="py-1.5 pr-3">{cf.year_fraction.toFixed(6)}</td>
                        <td className="py-1.5 pr-3 text-cyan-300">{cf.coupon_amount.toFixed(4)}</td>
                        <td className="py-1.5 pr-3">{cf.principal_repayment.toFixed(4)}</td>
                        <td className="py-1.5 pr-3 text-slate-400">
                          {cf.discount_factor !== undefined ? cf.discount_factor.toFixed(6) : "—"}
                        </td>
                        <td className="py-1.5 text-emerald-300">
                          {cf.present_value !== undefined ? cf.present_value.toFixed(4) : "—"}
                        </td>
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
