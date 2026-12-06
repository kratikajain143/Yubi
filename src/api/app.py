"""FastAPI REST API for the high-precision bond pricing engine."""

from __future__ import annotations

from contextlib import asynccontextmanager
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
from pathlib import Path
import time
import uuid
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src import __version__
from src.analytics.telemetry import EngineTelemetry, load_latest_benchmark_report
from src.api.schemas import (
    BatchItemResultSchema,
    BatchPriceRequest,
    BatchPriceResponse,
    BondRequestSchema,
    BondValuationResponse,
    CashFlowItemSchema,
    CashFlowScheduleResponse,
    ElasticityRequest,
    ElasticityResponse,
    ElasticityScenarioSchema,
    HealthResponse,
    PriceBondRequest,
    PricingConfigSchema,
    SensitivityPointSchema,
    SensitivityRequest,
    SensitivityResponse,
    YieldSolveRequest,
    YieldSolveResponse,
)
from src.batch.vectorized import (
    price_batch_reference,
    price_batch_scalar_loop,
    price_batch_vectorized,
)
from src.cashflows.schedule import generate_cash_flow_schedule
from src.core.exceptions import (
    BondEngineError,
    ConventionError,
    ElasticityError,
    MarketDataError,
    ScheduleError,
    ValidationError,
    YTMConvergenceError,
)
from src.core.models import AmortizationEntry, BondTermSheet, PricingConfig
from src.elasticity.demand import (
    ElasticityParameters,
    classify_elasticity,
    run_price_shock_scenarios,
)
from src.market_data.provider import JSONMarketDataProvider
from src.market_data.synthetic import generate_synthetic_snapshot
from src.pricing.reference import price_bond, price_sensitivity_ladder, solve_ytm
from src.utils.logging import get_logger

logger = get_logger("yubi_bond_engine.api")
ROOT_DIR = Path(__file__).resolve().parents[2]
SAMPLE_JSON_PATH = ROOT_DIR / "data" / "sample" / "synthetic_market_snapshot.json"
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"


def _to_pricing_config(schema: PricingConfigSchema) -> PricingConfig:
    return PricingConfig(
        currency_decimals=schema.currency_decimals,
        rounding_mode=schema.rounding_mode,
        zero_coupon_compounding_frequency=schema.zero_coupon_compounding_frequency,
        fixed_coupon_per_period=schema.fixed_coupon_per_period,
        adjust_accrual_dates=schema.adjust_accrual_dates,
    )


def _to_term_sheet(schema: BondRequestSchema) -> BondTermSheet:
    return BondTermSheet(
        bond_id=schema.bond_id,
        face_value=schema.face_value,
        coupon_rate=schema.coupon_rate,
        coupon_frequency=schema.coupon_frequency,
        issue_date=schema.issue_date,
        maturity_date=schema.maturity_date,
        settlement_date=schema.settlement_date,
        currency=schema.currency.upper(),
        market_yield=schema.market_yield,
        market_clean_price=schema.market_clean_price,
        day_count=schema.day_count,
        business_day_convention=schema.business_day_convention,
        holiday_calendar=schema.holiday_calendar,
        payment_calendar=schema.payment_calendar,
        custom_holidays=tuple(schema.custom_holidays),
        compounding=schema.compounding,
        redemption_value=schema.redemption_value,
        first_coupon_date=schema.first_coupon_date,
        last_coupon_date=schema.last_coupon_date,
        end_of_month=schema.end_of_month,
        amortization_schedule=tuple(
            AmortizationEntry(payment_date=a.payment_date, principal_amount=a.principal_amount)
            for a in schema.amortization_schedule
        ),
        is_callable=schema.is_callable,
        call_date=schema.call_date,
        call_price=schema.call_price,
        is_puttable=schema.is_puttable,
        put_date=schema.put_date,
        put_price=schema.put_price,
        issuer=schema.issuer,
        rating=schema.rating,
        credit_spread_bps=schema.credit_spread_bps,
    )


def _initialize_state(app: FastAPI) -> None:
    telemetry = EngineTelemetry()
    if SAMPLE_JSON_PATH.exists():
        snapshot = JSONMarketDataProvider(SAMPLE_JSON_PATH).load_snapshot()
    else:
        snapshot = generate_synthetic_snapshot(count=25, seed=42, snapshot_id="sample-synth-25")

    bonds = [q.to_term_sheet() for q in snapshot.quotes]
    init_report = price_batch_vectorized(bonds)
    telemetry.record_batch(init_report)
    app.state.telemetry = telemetry
    app.state.market_snapshot = snapshot


@asynccontextmanager
async def lifespan(app: FastAPI):
    _initialize_state(app)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Yubi High-Precision Bond Pricing Engine API",
        version=__version__,
        description=(
            "Deterministic fixed-income valuation, day-count convention, cash-flow scheduling, "
            "vectorized batch pricing, and demand elasticity REST API."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next: Any):
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = req_id
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.3f}"
        logger.info(
            "api_request",
            extra={
                "request_id": req_id,
                "endpoint": request.url.path,
                "status_code": response.status_code,
                "duration_ms": round(elapsed_ms, 3),
            },
        )
        return response

    @app.exception_handler(BondEngineError)
    async def domain_error_handler(request: Request, exc: BondEngineError):
        status = 422
        if isinstance(exc, (ValidationError, ConventionError, ScheduleError, ElasticityError)):
            status = 422
        elif isinstance(exc, MarketDataError):
            status = 400
        elif isinstance(exc, YTMConvergenceError):
            status = 422
        req_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=status,
            content={"detail": str(exc), "error_type": type(exc).__name__, "request_id": req_id},
        )

    def _ensure_state(request: Request) -> None:
        if not hasattr(request.app.state, "telemetry"):
            _initialize_state(request.app)

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    async def health(request: Request) -> HealthResponse:
        _ensure_state(request)
        return HealthResponse(
            status="ok",
            version=__version__,
            timestamp=datetime.now(timezone.utc),
            synthetic_sample_loaded=hasattr(request.app.state, "market_snapshot"),
        )

    @app.get("/market-data", tags=["Market Data"])
    async def get_market_data(
        request: Request,
        count: Optional[int] = Query(default=None, ge=1, le=5000),
        seed: int = Query(default=42, ge=1),
    ) -> dict[str, Any]:
        _ensure_state(request)
        snap = (
            generate_synthetic_snapshot(count=count, seed=seed)
            if count is not None
            else request.app.state.market_snapshot
        )
        return {
            "request_id": request.state.request_id,
            "snapshot_id": snap.snapshot_id,
            "is_synthetic": snap.is_synthetic,
            "source": snap.source,
            "valuation_timestamp": snap.valuation_timestamp.isoformat(),
            "benchmark_rates": {k: float(v) for k, v in snap.benchmark_rates.items()},
            "yield_curves": [
                {
                    "curve_name": pt.curve_name,
                    "currency": pt.currency,
                    "tenor_years": float(pt.tenor_years),
                    "yield_rate": float(pt.yield_rate),
                    "timestamp": pt.timestamp.isoformat(),
                }
                for pt in snap.yield_curves
            ],
            "quotes": [
                {
                    "bond_id": q.bond_id,
                    "currency": q.currency,
                    "face_value": float(q.face_value),
                    "coupon_rate": float(q.coupon_rate),
                    "coupon_frequency": int(q.coupon_frequency),
                    "issue_date": q.issue_date.isoformat(),
                    "maturity_date": q.maturity_date.isoformat(),
                    "settlement_date": q.settlement_date.isoformat(),
                    "day_count": q.day_count.value,
                    "business_day_convention": q.business_day_convention.value,
                    "holiday_calendar": q.holiday_calendar.value,
                    "compounding": q.compounding.value,
                    "market_yield": float(q.market_yield) if q.market_yield is not None else None,
                    "credit_spread_bps": float(q.credit_spread_bps) if q.credit_spread_bps is not None else None,
                    "issuer": q.issuer,
                    "rating": q.rating,
                    "timestamp": q.timestamp.isoformat(),
                }
                for q in snap.quotes
            ],
        }

    @app.post("/bonds/price", response_model=BondValuationResponse, tags=["Pricing"])
    async def api_price_bond(request: Request, payload: PriceBondRequest) -> BondValuationResponse:
        _ensure_state(request)
        t0 = time.perf_counter()
        bond = _to_term_sheet(payload.bond)
        cfg = _to_pricing_config(payload.config)
        res = price_bond(
            bond,
            yield_override=payload.yield_override,
            config=cfg,
            include_cash_flows=payload.include_cash_flows,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        request.app.state.telemetry.record_single(elapsed_ms, {"bond_id": res.bond_id})

        return BondValuationResponse(
            request_id=request.state.request_id,
            bond_id=res.bond_id,
            currency=res.currency,
            settlement_date=res.settlement_date,
            yield_used=float(res.yield_used),
            dirty_price=float(res.dirty_price),
            accrued_interest=float(res.accrued_interest),
            clean_price=float(res.clean_price),
            ytm=float(res.ytm) if res.ytm is not None else None,
            ytm_residual=float(res.ytm_residual) if res.ytm_residual is not None else None,
            macaulay_duration=float(res.macaulay_duration),
            modified_duration=float(res.modified_duration),
            convexity=float(res.convexity),
            dv01=float(res.dv01),
            cash_flows=[
                CashFlowItemSchema(
                    period_index=cf.period_index,
                    accrual_start=cf.accrual_start,
                    accrual_end=cf.accrual_end,
                    payment_date=cf.payment_date,
                    year_fraction=float(cf.year_fraction),
                    coupon_amount=float(cf.coupon_amount),
                    principal_repayment=float(cf.principal_repayment),
                    total_cash_flow=float(cf.total_cash_flow),
                    remaining_principal=float(cf.remaining_principal),
                    discount_time=float(cf.discount_time) if cf.discount_time is not None else None,
                    discount_factor=float(cf.discount_factor) if cf.discount_factor is not None else None,
                    present_value=float(cf.present_value) if cf.present_value is not None else None,
                )
                for cf in res.cash_flows
            ],
        )

    @app.post("/bonds/cashflows", response_model=CashFlowScheduleResponse, tags=["Pricing"])
    async def api_cashflows(request: Request, payload: PriceBondRequest) -> CashFlowScheduleResponse:
        _ensure_state(request)
        bond = _to_term_sheet(payload.bond)
        cfg = _to_pricing_config(payload.config)
        sched = generate_cash_flow_schedule(bond, cfg)
        return CashFlowScheduleResponse(
            request_id=request.state.request_id,
            bond_id=sched.bond_id,
            total_coupons=float(sched.total_coupons),
            total_principal=float(sched.total_principal),
            total_cash_flow=float(sched.total_cash_flow),
            items=[
                CashFlowItemSchema(
                    period_index=cf.period_index,
                    accrual_start=cf.accrual_start,
                    accrual_end=cf.accrual_end,
                    payment_date=cf.payment_date,
                    year_fraction=float(cf.year_fraction),
                    coupon_amount=float(cf.coupon_amount),
                    principal_repayment=float(cf.principal_repayment),
                    total_cash_flow=float(cf.total_cash_flow),
                    remaining_principal=float(cf.remaining_principal),
                )
                for cf in sched.items
            ],
        )

    @app.post("/bonds/yield", response_model=YieldSolveResponse, tags=["Pricing"])
    async def api_solve_yield(request: Request, payload: YieldSolveRequest) -> YieldSolveResponse:
        _ensure_state(request)
        bond = _to_term_sheet(payload.bond)
        cfg = _to_pricing_config(payload.config)
        ytm, residual = solve_ytm(
            bond,
            clean_price=payload.clean_price,
            dirty_price=payload.dirty_price,
            config=cfg,
        )
        return YieldSolveResponse(
            request_id=request.state.request_id,
            bond_id=bond.bond_id,
            ytm=float(ytm),
            residual=float(residual),
        )

    @app.post("/bonds/sensitivity", response_model=SensitivityResponse, tags=["Pricing"])
    async def api_sensitivity(request: Request, payload: SensitivityRequest) -> SensitivityResponse:
        _ensure_state(request)
        bond = _to_term_sheet(payload.bond)
        cfg = _to_pricing_config(payload.config)
        base_res = price_bond(bond, yield_override=payload.base_yield, config=cfg, include_cash_flows=False)
        ladder = price_sensitivity_ladder(
            bond,
            payload.yield_shifts_bps,
            base_yield=payload.base_yield,
            config=cfg,
        )
        return SensitivityResponse(
            request_id=request.state.request_id,
            bond_id=bond.bond_id,
            base_yield=float(base_res.yield_used),
            base_dirty_price=float(base_res.dirty_price),
            modified_duration=float(base_res.modified_duration),
            convexity=float(base_res.convexity),
            points=[
                SensitivityPointSchema(
                    shift_bps=float(pt["shift_bps"]),
                    yield_rate=float(pt["yield"]),
                    actual_dirty_price=float(pt["actual_dirty_price"]),
                    actual_clean_price=float(pt["actual_clean_price"]),
                    duration_approx_dirty=float(pt["duration_approx_dirty"]),
                    convexity_approx_dirty=float(pt["convexity_approx_dirty"]),
                )
                for pt in ladder
            ],
        )

    @app.post("/bonds/batch-price", response_model=BatchPriceResponse, tags=["Batch"])
    async def api_batch_price(request: Request, payload: BatchPriceRequest) -> BatchPriceResponse:
        _ensure_state(request)
        cfg = _to_pricing_config(payload.config)
        if payload.mode == "reference":
            report = price_batch_reference(payload.bonds, config=cfg)
        elif payload.mode == "scalar":
            report = price_batch_scalar_loop(payload.bonds, config=cfg)
        else:
            report = price_batch_vectorized(payload.bonds, config=cfg, batch_size=payload.batch_size)

        request.app.state.telemetry.record_batch(report)
        return BatchPriceResponse(
            request_id=request.state.request_id,
            engine_mode=report.engine_mode,
            total_records=report.total_records,
            succeeded=report.succeeded,
            failed=report.failed,
            elapsed_ms=round(report.elapsed_ms, 4),
            throughput_bonds_per_sec=round(report.throughput_bonds_per_sec, 2),
            per_bond_latency_us=round(report.per_bond_latency_us, 4),
            results=[
                BatchItemResultSchema(
                    index=r.index,
                    bond_id=r.bond_id,
                    status=r.status,
                    currency=r.currency,
                    dirty_price=r.dirty_price,
                    accrued_interest=r.accrued_interest,
                    clean_price=r.clean_price,
                    yield_used=r.yield_used,
                    macaulay_duration=r.macaulay_duration,
                    modified_duration=r.modified_duration,
                    convexity=r.convexity,
                    dv01=r.dv01,
                    num_cash_flows=r.num_cash_flows,
                    error=r.error,
                )
                for r in report.results
            ],
        )

    @app.post("/bonds/batch-price-csv", response_model=BatchPriceResponse, tags=["Batch"])
    async def api_batch_price_csv(request: Request, file: UploadFile = File(...)) -> BatchPriceResponse:
        _ensure_state(request)
        raw_bytes = await file.read()
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="CSV upload must be UTF-8 encoded.") from exc

        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise HTTPException(status_code=400, detail="Uploaded CSV is empty or missing header row.")
        rows = [dict(row) for row in reader]
        if not rows:
            raise HTTPException(status_code=400, detail="Uploaded CSV contains zero data rows.")

        report = price_batch_vectorized(rows)
        request.app.state.telemetry.record_batch(report)
        return BatchPriceResponse(
            request_id=request.state.request_id,
            engine_mode=report.engine_mode,
            total_records=report.total_records,
            succeeded=report.succeeded,
            failed=report.failed,
            elapsed_ms=round(report.elapsed_ms, 4),
            throughput_bonds_per_sec=round(report.throughput_bonds_per_sec, 2),
            per_bond_latency_us=round(report.per_bond_latency_us, 4),
            results=[
                BatchItemResultSchema(
                    index=r.index,
                    bond_id=r.bond_id,
                    status=r.status,
                    currency=r.currency,
                    dirty_price=r.dirty_price,
                    accrued_interest=r.accrued_interest,
                    clean_price=r.clean_price,
                    yield_used=r.yield_used,
                    macaulay_duration=r.macaulay_duration,
                    modified_duration=r.modified_duration,
                    convexity=r.convexity,
                    dv01=r.dv01,
                    num_cash_flows=r.num_cash_flows,
                    error=r.error,
                )
                for r in report.results
            ],
        )

    @app.post("/demand/elasticity", response_model=ElasticityResponse, tags=["Elasticity"])
    async def api_demand_elasticity(request: Request, payload: ElasticityRequest) -> ElasticityResponse:
        _ensure_state(request)
        params = ElasticityParameters(
            baseline_price=payload.baseline_price,
            baseline_quantity=payload.baseline_quantity,
            elasticity=payload.elasticity,
        )
        scenarios = run_price_shock_scenarios(params, payload.price_shocks_pct)
        return ElasticityResponse(
            request_id=request.state.request_id,
            baseline_price=float(payload.baseline_price),
            baseline_quantity=float(payload.baseline_quantity),
            elasticity=float(payload.elasticity),
            classification=classify_elasticity(payload.elasticity),
            scenarios=[
                ElasticityScenarioSchema(
                    new_price=float(s.new_price),
                    price_change_pct=float(s.price_change_pct),
                    quantity_demanded=float(s.quantity_demanded),
                    quantity_change_pct=float(s.quantity_change_pct),
                    implied_arc_elasticity=float(s.implied_arc_elasticity),
                    notional_revenue=float(s.notional_revenue),
                    revenue_change_pct=float(s.revenue_change_pct),
                    classification=s.classification,
                )
                for s in scenarios
            ],
        )

    @app.get("/analytics/summary", tags=["Analytics"])
    async def api_analytics_summary(request: Request) -> dict[str, Any]:
        _ensure_state(request)
        snap = request.app.state.telemetry.snapshot()
        snap["request_id"] = request.state.request_id
        return snap

    @app.get("/benchmarks", tags=["Analytics"])
    async def api_benchmarks(request: Request) -> dict[str, Any]:
        _ensure_state(request)
        report = load_latest_benchmark_report(ROOT_DIR / "benchmarks" / "results")
        return {
            "request_id": request.state.request_id,
            "available": report is not None,
            "report": report,
        }

    # Serve built frontend SPA if available
    if FRONTEND_DIST_DIR.exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIST_DIR), html=True), name="frontend")

    return app


app = create_app()
