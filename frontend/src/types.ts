export type DayCountConvention =
  | "ACT/ACT_ISDA"
  | "ACT/ACT_ICMA"
  | "ACT/360"
  | "ACT/365F"
  | "30/360_US"
  | "30E/360";

export type BusinessDayConvention =
  | "UNADJUSTED"
  | "FOLLOWING"
  | "MODIFIED_FOLLOWING"
  | "PRECEDING";

export type HolidayCalendarName =
  | "NONE"
  | "WEEKEND_ONLY"
  | "US_SIFMA"
  | "INDIA_NSE"
  | "TARGET";

export type CompoundingConvention = "PERIODIC" | "CONTINUOUS" | "ANNUAL";

export interface BondInput {
  bond_id: string;
  face_value: string;
  coupon_rate: string;
  coupon_frequency: number;
  issue_date: string;
  maturity_date: string;
  settlement_date: string;
  currency: string;
  market_yield?: string;
  day_count: DayCountConvention;
  business_day_convention: BusinessDayConvention;
  holiday_calendar: HolidayCalendarName;
  compounding: CompoundingConvention;
}

export interface CashFlowItem {
  period_index: number;
  accrual_start: string;
  accrual_end: string;
  payment_date: string;
  year_fraction: number;
  coupon_amount: number;
  principal_repayment: number;
  total_cash_flow: number;
  remaining_principal: number;
  discount_time?: number;
  discount_factor?: number;
  present_value?: number;
}

export interface BondValuationResponse {
  request_id: string;
  bond_id: string;
  currency: string;
  settlement_date: string;
  yield_used: number;
  dirty_price: number;
  accrued_interest: number;
  clean_price: number;
  ytm: number | null;
  macaulay_duration: number;
  modified_duration: number;
  convexity: number;
  dv01: number;
  cash_flows: CashFlowItem[];
}

export interface SensitivityPoint {
  shift_bps: number;
  yield_rate: number;
  actual_dirty_price: number;
  actual_clean_price: number;
  duration_approx_dirty: number;
  convexity_approx_dirty: number;
}

export interface SensitivityResponse {
  request_id: string;
  bond_id: string;
  base_yield: number;
  base_dirty_price: number;
  modified_duration: number;
  convexity: number;
  points: SensitivityPoint[];
}

export interface ElasticityScenario {
  new_price: number;
  price_change_pct: number;
  quantity_demanded: number;
  quantity_change_pct: number;
  implied_arc_elasticity: number;
  notional_revenue: number;
  revenue_change_pct: number;
  classification: "ELASTIC" | "UNIT_ELASTIC" | "INELASTIC" | "PERFECTLY_INELASTIC";
}

export interface ElasticityResponse {
  request_id: string;
  baseline_price: number;
  baseline_quantity: number;
  elasticity: number;
  classification: "ELASTIC" | "UNIT_ELASTIC" | "INELASTIC" | "PERFECTLY_INELASTIC";
  scenarios: ElasticityScenario[];
}

export interface BatchItemResult {
  index: number;
  bond_id: string;
  status: "ok" | "error";
  currency?: string;
  dirty_price?: number;
  accrued_interest?: number;
  clean_price?: number;
  yield_used?: number;
  macaulay_duration?: number;
  modified_duration?: number;
  convexity?: number;
  dv01?: number;
  num_cash_flows: number;
  error?: string;
}

export interface BatchPriceResponse {
  request_id: string;
  engine_mode: string;
  total_records: number;
  succeeded: number;
  failed: number;
  elapsed_ms: number;
  throughput_bonds_per_sec: number;
  per_bond_latency_us: number;
  results: BatchItemResult[];
}

export interface AnalyticsSummary {
  total_bonds_processed: number;
  total_batch_runs: number;
  last_batch_throughput_bonds_per_sec: number;
  last_batch_elapsed_ms: number;
  avg_execution_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  portfolio_summary: {
    total_bonds?: number;
    succeeded?: number;
    failed?: number;
    avg_clean_price?: number;
    avg_dirty_price?: number;
    avg_yield?: number;
    avg_macaulay_duration?: number;
    avg_modified_duration?: number;
    avg_convexity?: number;
    avg_dv01?: number;
    elapsed_ms?: number;
    throughput_bonds_per_sec?: number;
  };
  updated_at: string;
}

export interface BenchmarkScaleRow {
  scale: number;
  reference_decimal: {
    mean_ms: number;
    p50_ms: number;
    p95_ms: number;
    p99_ms: number;
    per_bond_us: number;
    throughput_bonds_per_sec: number;
    peak_traced_memory_mb: number;
  } | null;
  batch_scalar_float: {
    mean_ms: number;
    p50_ms: number;
    p95_ms: number;
    p99_ms: number;
    per_bond_us: number;
    throughput_bonds_per_sec: number;
    peak_traced_memory_mb: number;
  };
  vectorized_numpy: {
    mean_ms: number;
    p50_ms: number;
    p95_ms: number;
    p99_ms: number;
    per_bond_us: number;
    throughput_bonds_per_sec: number;
    peak_traced_memory_mb: number;
  };
  speedup_vectorized_vs_reference: number | null;
  speedup_vectorized_vs_scalar: number | null;
}

export interface BenchmarkReportResponse {
  available: boolean;
  report: {
    environment: {
      os: string;
      python_version: string;
      cpu_cores_logical: number;
      ram_total_gb: number;
      dependencies: Record<string, string>;
    };
    benchmarks: BenchmarkScaleRow[];
  } | null;
}
