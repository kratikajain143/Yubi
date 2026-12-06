import type {
  AnalyticsSummary,
  BatchPriceResponse,
  BenchmarkReportResponse,
  BondInput,
  BondValuationResponse,
  ElasticityResponse,
  SensitivityResponse,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${url}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data?.detail || `HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  health: () => requestJson<{ status: string; version: string }>("/health"),
  analyticsSummary: () => requestJson<AnalyticsSummary>("/analytics/summary"),
  benchmarks: () => requestJson<BenchmarkReportResponse>("/benchmarks"),
  marketData: (count = 25) =>
    requestJson<{
      snapshot_id: string;
      is_synthetic: boolean;
      quotes: Array<Record<string, unknown>>;
      yield_curves: Array<{
        curve_name: string;
        currency: string;
        tenor_years: number;
        yield_rate: number;
      }>;
    }>(`/market-data?count=${count}`),
  priceBond: (bond: BondInput) =>
    requestJson<BondValuationResponse>("/bonds/price", {
      method: "POST",
      body: JSON.stringify({ bond, include_cash_flows: true }),
    }),
  sensitivity: (bond: BondInput) =>
    requestJson<SensitivityResponse>("/bonds/sensitivity", {
      method: "POST",
      body: JSON.stringify({ bond }),
    }),
  elasticity: (payload: {
    baseline_price: string;
    baseline_quantity: string;
    elasticity: string;
  }) =>
    requestJson<ElasticityResponse>("/demand/elasticity", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  batchPrice: (bonds: Array<Record<string, unknown>>, mode = "vectorized") =>
    requestJson<BatchPriceResponse>("/bonds/batch-price", {
      method: "POST",
      body: JSON.stringify({ bonds, mode }),
    }),
  batchPriceCsv: async (file: File): Promise<BatchPriceResponse> => {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${BASE}/bonds/batch-price-csv`, {
      method: "POST",
      body: form,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data?.detail || `HTTP ${res.status}`);
    }
    return data as BatchPriceResponse;
  },
};
