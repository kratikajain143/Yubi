"""Strict Pydantic v2 request and response schemas for the FastAPI REST API."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from src.core.enums import (
    BusinessDayConvention,
    CompoundingConvention,
    CouponFrequency,
    DayCountConvention,
    ElasticityClassification,
    HolidayCalendarName,
    RoundingConvention,
)


class AmortizationEntrySchema(BaseModel):
    payment_date: date
    principal_amount: Decimal = Field(gt=0)


class PricingConfigSchema(BaseModel):
    currency_decimals: int = Field(default=6, ge=0, le=12)
    rounding_mode: RoundingConvention = RoundingConvention.HALF_EVEN
    zero_coupon_compounding_frequency: Literal[1, 2, 4, 12] = 2
    fixed_coupon_per_period: bool = False
    adjust_accrual_dates: bool = False


class BondRequestSchema(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    bond_id: str = Field(min_length=1, max_length=128)
    face_value: Decimal = Field(gt=0)
    coupon_rate: Decimal = Field(ge=0)
    coupon_frequency: CouponFrequency
    issue_date: date
    maturity_date: date
    settlement_date: date
    currency: str = Field(default="USD", min_length=3, max_length=3)
    market_yield: Optional[Decimal] = None
    market_clean_price: Optional[Decimal] = Field(default=None, gt=0)
    day_count: DayCountConvention = DayCountConvention.ACT_ACT_ICMA
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    holiday_calendar: HolidayCalendarName = HolidayCalendarName.NONE
    payment_calendar: Optional[HolidayCalendarName] = None
    custom_holidays: list[date] = Field(default_factory=list)
    compounding: CompoundingConvention = CompoundingConvention.PERIODIC
    redemption_value: Optional[Decimal] = Field(default=None, gt=0)
    first_coupon_date: Optional[date] = None
    last_coupon_date: Optional[date] = None
    end_of_month: Optional[bool] = None
    amortization_schedule: list[AmortizationEntrySchema] = Field(default_factory=list)
    is_callable: bool = False
    call_date: Optional[date] = None
    call_price: Optional[Decimal] = Field(default=None, gt=0)
    is_puttable: bool = False
    put_date: Optional[date] = None
    put_price: Optional[Decimal] = Field(default=None, gt=0)
    issuer: Optional[str] = None
    rating: Optional[str] = None
    credit_spread_bps: Optional[Decimal] = None


class PriceBondRequest(BaseModel):
    bond: BondRequestSchema
    yield_override: Optional[Decimal] = None
    config: PricingConfigSchema = Field(default_factory=PricingConfigSchema)
    include_cash_flows: bool = True


class CashFlowItemSchema(BaseModel):
    period_index: int
    accrual_start: date
    accrual_end: date
    payment_date: date
    year_fraction: float
    coupon_amount: float
    principal_repayment: float
    total_cash_flow: float
    remaining_principal: float
    discount_time: Optional[float] = None
    discount_factor: Optional[float] = None
    present_value: Optional[float] = None


class BondValuationResponse(BaseModel):
    request_id: str
    bond_id: str
    currency: str
    settlement_date: date
    yield_used: float
    dirty_price: float
    accrued_interest: float
    clean_price: float
    ytm: Optional[float]
    ytm_residual: Optional[float] = None
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float
    cash_flows: list[CashFlowItemSchema] = Field(default_factory=list)


class CashFlowScheduleResponse(BaseModel):
    request_id: str
    bond_id: str
    total_coupons: float
    total_principal: float
    total_cash_flow: float
    items: list[CashFlowItemSchema]


class YieldSolveRequest(BaseModel):
    bond: BondRequestSchema
    clean_price: Optional[Decimal] = Field(default=None, gt=0)
    dirty_price: Optional[Decimal] = Field(default=None, gt=0)
    config: PricingConfigSchema = Field(default_factory=PricingConfigSchema)


class YieldSolveResponse(BaseModel):
    request_id: str
    bond_id: str
    ytm: float
    residual: float


class SensitivityRequest(BaseModel):
    bond: BondRequestSchema
    base_yield: Optional[Decimal] = None
    yield_shifts_bps: list[Decimal] = Field(
        default_factory=lambda: [
            Decimal("-200"),
            Decimal("-150"),
            Decimal("-100"),
            Decimal("-50"),
            Decimal("-25"),
            Decimal("0"),
            Decimal("25"),
            Decimal("50"),
            Decimal("100"),
            Decimal("150"),
            Decimal("200"),
        ]
    )
    config: PricingConfigSchema = Field(default_factory=PricingConfigSchema)


class SensitivityPointSchema(BaseModel):
    shift_bps: float
    yield_rate: float
    actual_dirty_price: float
    actual_clean_price: float
    duration_approx_dirty: float
    convexity_approx_dirty: float


class SensitivityResponse(BaseModel):
    request_id: str
    bond_id: str
    base_yield: float
    base_dirty_price: float
    modified_duration: float
    convexity: float
    points: list[SensitivityPointSchema]


class BatchPriceRequest(BaseModel):
    bonds: list[dict[str, Any]] = Field(min_length=1)
    mode: Literal["vectorized", "scalar", "reference"] = "vectorized"
    batch_size: int = Field(default=10000, ge=1, le=100000)
    config: PricingConfigSchema = Field(default_factory=PricingConfigSchema)


class BatchItemResultSchema(BaseModel):
    index: int
    bond_id: str
    status: Literal["ok", "error"]
    currency: Optional[str] = None
    dirty_price: Optional[float] = None
    accrued_interest: Optional[float] = None
    clean_price: Optional[float] = None
    yield_used: Optional[float] = None
    macaulay_duration: Optional[float] = None
    modified_duration: Optional[float] = None
    convexity: Optional[float] = None
    dv01: Optional[float] = None
    num_cash_flows: int = 0
    error: Optional[str] = None


class BatchPriceResponse(BaseModel):
    request_id: str
    engine_mode: str
    total_records: int
    succeeded: int
    failed: int
    elapsed_ms: float
    throughput_bonds_per_sec: float
    per_bond_latency_us: float
    results: list[BatchItemResultSchema]


class ElasticityRequest(BaseModel):
    baseline_price: Decimal = Field(gt=0)
    baseline_quantity: Decimal = Field(gt=0)
    elasticity: Decimal = Field(ge=0)
    price_shocks_pct: list[Decimal] = Field(
        default_factory=lambda: [
            Decimal("-15"),
            Decimal("-10"),
            Decimal("-5"),
            Decimal("-2"),
            Decimal("0"),
            Decimal("2"),
            Decimal("5"),
            Decimal("10"),
            Decimal("15"),
        ]
    )


class ElasticityScenarioSchema(BaseModel):
    new_price: float
    price_change_pct: float
    quantity_demanded: float
    quantity_change_pct: float
    implied_arc_elasticity: float
    notional_revenue: float
    revenue_change_pct: float
    classification: ElasticityClassification


class ElasticityResponse(BaseModel):
    request_id: str
    baseline_price: float
    baseline_quantity: float
    elasticity: float
    classification: ElasticityClassification
    scenarios: list[ElasticityScenarioSchema]


class HealthResponse(BaseModel):
    status: str
    version: str
    timestamp: datetime
    synthetic_sample_loaded: bool
