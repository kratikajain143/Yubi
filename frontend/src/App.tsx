import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { BatchTab } from "./components/BatchTab";
import { CalculatorTab } from "./components/CalculatorTab";
import { ElasticityTab } from "./components/ElasticityTab";
import { OverviewTab } from "./components/OverviewTab";
import { SensitivityTab } from "./components/SensitivityTab";
import type {
  AnalyticsSummary,
  BenchmarkReportResponse,
  BondInput,
  BondValuationResponse,
  ElasticityResponse,
  SensitivityResponse,
} from "./types";

type TabId = "overview" | "calculator" | "sensitivity" | "elasticity" | "batch";

const DEFAULT_BOND: BondInput = {
  bond_id: "YUBI-UST-5Y",
  face_value: "1000",
  coupon_rate: "0.055",
  coupon_frequency: 2,
  issue_date: "2025-01-15",
  maturity_date: "2030-01-15",
  settlement_date: "2026-06-17",
  currency: "USD",
  market_yield: "0.0495",
  day_count: "ACT/ACT_ICMA",
  business_day_convention: "MODIFIED_FOLLOWING",
  holiday_calendar: "US_SIFMA",
  compounding: "PERIODIC",
};

export const App: React.FC = () => {
  const [tab, setTab] = useState<TabId>("overview");
  const [bond, setBond] = useState<BondInput>(DEFAULT_BOND);
  const [apiHealthy, setApiHealthy] = useState<boolean | null>(null);
  const [summary, setSummary] = useState<AnalyticsSummary | null>(null);
  const [benchmarks, setBenchmarks] = useState<BenchmarkReportResponse | null>(null);
  const [yieldCurves, setYieldCurves] = useState<
    Array<{ curve_name: string; currency: string; tenor_years: number; yield_rate: number }>
  >([]);
  const [valuation, setValuation] = useState<BondValuationResponse | null>(null);
  const [sensitivity, setSensitivity] = useState<SensitivityResponse | null>(null);
  const [elasticity, setElasticity] = useState<ElasticityResponse | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const [h, s, b, m] = await Promise.all([
        api.health(),
        api.analyticsSummary(),
        api.benchmarks(),
        api.marketData(25),
      ]);
      setApiHealthy(h.status === "ok");
      setSummary(s);
      setBenchmarks(b);
      setYieldCurves(m.yield_curves);
    } catch {
      setApiHealthy(false);
    }
  }, []);

  const refreshSensitivity = useCallback(async () => {
    try {
      const res = await api.sensitivity(bond);
      setSensitivity(res);
    } catch {
      // handled gracefully
    }
  }, [bond]);

  useEffect(() => {
    void loadOverview();
    void api.priceBond(DEFAULT_BOND).then(setValuation).catch(() => {});
    void api.sensitivity(DEFAULT_BOND).then(setSensitivity).catch(() => {});
    void api
      .elasticity({ baseline_price: "100", baseline_quantity: "1000", elasticity: "1.35" })
      .then(setElasticity)
      .catch(() => {});
  }, [loadOverview]);

  const tabs: Array<{ id: TabId; label: string }> = [
    { id: "overview", label: "Overview & Telemetry" },
    { id: "calculator", label: "Pricer & Cash Flows" },
    { id: "sensitivity", label: "Yield Sensitivity" },
    { id: "elasticity", label: "Demand Elasticity" },
    { id: "batch", label: "Batch Processor" },
  ];

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/15 font-mono text-sm font-bold text-cyan-400 ring-1 ring-cyan-500/30">
              YB
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-slate-100 sm:text-base">
                Yubi Fixed-Income Pricing & Risk Workbench
              </h1>
              <p className="text-[11px] text-slate-400">
                Decimal Reference Core · Vectorized NumPy Batch · Demand Elasticity Engine
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2.5 text-xs">
            <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-300">
              Synthetic Sample Data
            </span>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                apiHealthy
                  ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border border-rose-500/30 bg-rose-500/10 text-rose-300"
              }`}
            >
              {apiHealthy ? "Engine Online" : apiHealthy === false ? "Engine Offline" : "Connecting..."}
            </span>
          </div>
        </div>
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 sm:px-6">
          {tabs.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`whitespace-nowrap border-b-2 px-4 py-2.5 text-xs font-medium transition ${
                tab === t.id
                  ? "border-cyan-400 text-cyan-300"
                  : "border-transparent text-slate-400 hover:text-slate-200"
              }`}
            >
              {t.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {tab === "overview" && (
          <OverviewTab
            summary={summary}
            benchmarks={benchmarks}
            yieldCurves={yieldCurves}
            onRefresh={() => void loadOverview()}
          />
        )}
        {tab === "calculator" && (
          <CalculatorTab
            bond={bond}
            onBondChange={setBond}
            valuation={valuation}
            onValuationUpdate={(v) => {
              setValuation(v);
              void loadOverview();
              void refreshSensitivity();
            }}
          />
        )}
        {tab === "sensitivity" && (
          <SensitivityTab sensitivity={sensitivity} onRefresh={() => void refreshSensitivity()} />
        )}
        {tab === "elasticity" && <ElasticityTab initialData={elasticity} />}
        {tab === "batch" && <BatchTab onBatchCompleted={() => void loadOverview()} />}
      </main>
    </div>
  );
};
export default App;
