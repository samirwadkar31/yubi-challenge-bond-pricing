"""Term-sheet and result records. These are the engine's public data types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Bond:
    id: str
    instrument: str
    face: Decimal
    coupon_rate: Decimal
    frequency: int
    day_count: str
    dated: date
    maturity: date
    settlement: date
    business_day_convention: str
    end_of_month: bool
    first_coupon: date | None
    ex_coupon_days: int
    discount_timing: str
    quote_type: str
    quote_value: Decimal
    quote_per: str
    compounding_frequency: int
    benchmark_yield: Decimal | None


@dataclass(frozen=True)
class Period:
    accrual_start: date
    accrual_end: date
    payment_date: date
    regular: bool
    coupon: Decimal
    units: Decimal


@dataclass(frozen=True)
class CashFlow:
    payment_date: date
    accrual_end: date
    amount: Decimal
    period_exponent: Decimal
    year_fraction: Decimal


@dataclass
class PricedBond:
    bond_id: str
    instrument: str
    settlement: date
    settlement_is_business_day: bool
    warnings: list[str] = field(default_factory=list)
    dirty: Decimal | None = None
    clean: Decimal | None = None
    accrued: Decimal | None = None
    ytm: Decimal | None = None
    compounding_frequency: int | None = None
    macaulay_years: Decimal | None = None
    modified_duration: Decimal | None = None
    convexity: Decimal | None = None
    dv01: Decimal | None = None
    curve_dirty: Decimal | None = None
    z_spread: Decimal | None = None
    curve_extrapolated: bool = False
    ex_coupon: bool = False
    discount_timing: str = "accrual_end"
    cashflows: list[CashFlow] = field(default_factory=list)
    discount_factors: list[Decimal] = field(default_factory=list)
    present_values: list[Decimal] = field(default_factory=list)
    elasticity_slope_per_bp: Decimal | None = None
    elasticity_r_squared: Decimal | None = None
    price_elasticity: Decimal | None = None
    offer_spread_bps: Decimal | None = None
    quantity_at_offer: Decimal | None = None
    quantity_pct_change_per_bp: Decimal | None = None
    fast_clean: Decimal | None = None
    error: str | None = None


@dataclass(frozen=True)
class DemandFit:
    log_intercept: Decimal
    slope_per_bp: Decimal
    r_squared: Decimal
    observations: int
