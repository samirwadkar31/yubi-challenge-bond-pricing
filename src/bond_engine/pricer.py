"""High-precision bond pricing.

Coupon bonds are discounted on a compound period grid. Regular periods have
weight 1 and pay face * rate / frequency. The yield quote is periodic:

    DF = (1 + y/k) ** (-k * t_years)

with t_years = period_weight / coupon_frequency. On a coupon date, when the
coupon rate equals y, k equals the coupon frequency, and every remaining
weight is 1, the clean price per 100 is exactly 100. Between coupon dates the
clean price is not forced to 100: accrued interest is a linear day-count slice
of the coupon, while the discount factor is compound.

Bills use a simple money-market yield, P = face / (1 + y * t).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bond_engine.busday import HolidayCalendar
from bond_engine.curve import ZeroCurve
from bond_engine.daycount import elapsed_ratio, year_fraction
from bond_engine.elasticity import percent_change_per_bp, price_elasticity, quantity_at
from bond_engine.errors import ConventionError, MarketDataError, SolverError
from bond_engine.model import Bond, CashFlow, DemandFit, Period, PricedBond
from bond_engine.numeric import D
from bond_engine.schedule import build_periods
from bond_engine.solver import solve_decreasing


@dataclass(frozen=True)
class Prepared:
    bond: Bond
    flows: tuple[CashFlow, ...]
    accrued: Decimal
    ex_coupon: bool
    warnings: tuple[str, ...]


def price_bond(
    bond: Bond,
    calendar: HolidayCalendar,
    curve: ZeroCurve | None = None,
    demand: DemandFit | None = None,
) -> PricedBond:
    if bond.instrument == "bill":
        return _price_bill(bond, calendar, curve, demand)
    if bond.instrument != "coupon_bond":
        raise ConventionError(f"unknown instrument {bond.instrument!r}")
    prepared = prepare_coupon(bond, calendar)
    result = PricedBond(
        bond_id=bond.id,
        instrument=bond.instrument,
        settlement=bond.settlement,
        settlement_is_business_day=calendar.is_business_day(bond.settlement),
        warnings=list(prepared.warnings),
        accrued=prepared.accrued,
        ex_coupon=prepared.ex_coupon,
        discount_timing=bond.discount_timing,
        cashflows=list(prepared.flows),
        compounding_frequency=bond.compounding_frequency,
    )
    if not result.settlement_is_business_day:
        result.warnings.append("settlement date is not a business day; it was not moved")
    ytm = _resolve_yield(prepared, bond)
    dirty, slope, second, mac_num, dfs, pvs = discount_cashflows(
        prepared.flows,
        ytm,
        bond.frequency,
        bond.compounding_frequency,
    )
    result.ytm = ytm
    result.dirty = dirty
    result.clean = dirty - prepared.accrued
    result.discount_factors = dfs
    result.present_values = pvs
    _fill_risk(result, dirty, slope, second, mac_num, ytm, bond.compounding_frequency)
    result.fast_clean = _fast_clean(prepared, ytm)
    _fill_curve(result, prepared, bond, curve, dirty)
    _fill_elasticity(result, bond, demand, dirty, slope, ytm)
    _warn_par_gap(result, bond, prepared.accrued)
    return result


def prepare_coupon(bond: Bond, calendar: HolidayCalendar) -> Prepared:
    if bond.compounding_frequency <= 0:
        raise ConventionError("yield compounding frequency must be positive")
    if bond.discount_timing not in ("accrual_end", "payment_date"):
        raise ConventionError(f"unknown discount timing {bond.discount_timing!r}")
    if bond.settlement < bond.dated or bond.settlement >= bond.maturity:
        raise ConventionError("settlement must sit on or after dated and strictly before maturity")
    periods = build_periods(bond, calendar)
    current = _current_period(periods, bond.settlement)
    ratio = elapsed_ratio(
        bond.day_count,
        current.accrual_start,
        current.accrual_end,
        bond.settlement,
        frequency=bond.frequency,
        anchor=current.accrual_end,
        end_of_month=bond.end_of_month,
    )
    accrued = current.coupon * ratio
    ex_coupon = _in_ex_window(bond, calendar, current)
    if ex_coupon:
        accrued -= current.coupon
    weights = _accrual_exponents(bond, periods)
    flows: list[CashFlow] = []
    for period in periods:
        include = _include(bond, period)
        if not include:
            continue
        amount = period.coupon
        if ex_coupon and period.accrual_end == current.accrual_end:
            amount -= period.coupon
        if period.accrual_end == bond.maturity:
            amount += bond.face
        exponent = _payment_exponent(bond, period, weights[period.accrual_end])
        if exponent <= 0:
            raise ConventionError("cash flow discount exponent is not positive")
        flows.append(
            CashFlow(
                payment_date=period.payment_date,
                accrual_end=period.accrual_end,
                amount=amount,
                period_exponent=exponent,
                year_fraction=exponent / D(bond.frequency),
            )
        )
    if not flows:
        raise ConventionError("bond has no remaining cash flows at this settlement")
    warnings: list[str] = []
    return Prepared(bond, tuple(flows), accrued, ex_coupon, tuple(warnings))


def discount_cashflows(
    flows: tuple[CashFlow, ...] | list[CashFlow],
    yield_rate: Decimal,
    coupon_frequency: int,
    yield_frequency: int,
) -> tuple[Decimal, Decimal, Decimal, Decimal, list[Decimal], list[Decimal]]:
    """Return dirty, dDirty/dy, d2Dirty/dy2, sum(t * pv), discount factors, pvs."""
    frequency = D(yield_frequency)
    growth = D(1) + D(yield_rate) / frequency
    if growth <= 0:
        raise SolverError("yield is at or below the compounding singularity")
    dirty = D(0)
    first = D(0)
    second = D(0)
    mac_num = D(0)
    dfs: list[Decimal] = []
    pvs: list[Decimal] = []
    for flow in flows:
        t_years = flow.period_exponent / D(coupon_frequency)
        power = frequency * t_years
        df = growth ** (-power)
        pv = flow.amount * df
        d_first = -pv * t_years / growth
        d_second = pv * t_years * (t_years + (D(1) / frequency)) / (growth * growth)
        dirty += pv
        first += d_first
        second += d_second
        mac_num += t_years * pv
        dfs.append(df)
        pvs.append(pv)
    return dirty, first, second, mac_num, dfs, pvs


def _resolve_yield(prepared: Prepared, bond: Bond) -> Decimal:
    if bond.quote_type == "yield":
        return D(bond.quote_value)
    if bond.quote_type != "clean_price":
        raise ConventionError(f"coupon bonds do not accept quote type {bond.quote_type!r}")
    target_dirty = _quoted_notional(bond) + prepared.accrued

    def evaluate(level: Decimal) -> tuple[Decimal, Decimal]:
        dirty, slope, *_ = discount_cashflows(
            prepared.flows, level, bond.frequency, bond.compounding_frequency
        )
        scale = bond.face / D(100)
        return dirty / scale, slope / scale

    return solve_decreasing(
        evaluate,
        target_dirty / (bond.face / D(100)),
        compounding_frequency=bond.compounding_frequency,
    )


def _quoted_notional(bond: Bond) -> Decimal:
    if bond.quote_per == "100":
        return D(bond.quote_value) * bond.face / D(100)
    if bond.quote_per == "face":
        return D(bond.quote_value)
    raise ConventionError(f"unknown quote notional basis {bond.quote_per!r}")


def _fill_risk(
    result: PricedBond,
    dirty: Decimal,
    slope: Decimal,
    second: Decimal,
    mac_num: Decimal,
    ytm: Decimal,
    yield_frequency: int,
) -> None:
    if dirty <= 0:
        raise SolverError("dirty price is not positive")
    growth = D(1) + ytm / D(yield_frequency)
    result.macaulay_years = mac_num / dirty
    result.modified_duration = result.macaulay_years / growth
    result.convexity = second / dirty
    result.dv01 = -slope * D("0.0001")


def _fill_curve(
    result: PricedBond,
    prepared: Prepared,
    bond: Bond,
    curve: ZeroCurve | None,
    dirty: Decimal,
) -> None:
    if curve is None:
        return
    try:
        curve_dirty, _, extrapolated = _curve_value(prepared, bond, curve, D(0))
        result.curve_dirty = curve_dirty
        result.curve_extrapolated = extrapolated
        if extrapolated:
            result.warnings.append("curve extrapolation was used past the last pillar")

        def evaluate(spread: Decimal) -> tuple[Decimal, Decimal]:
            value, slope, _ = _curve_value(prepared, bond, curve, spread)
            scale = bond.face / D(100)
            return value / scale, slope / scale

        result.z_spread = solve_decreasing(
            evaluate,
            dirty / (bond.face / D(100)),
            compounding_frequency=bond.compounding_frequency,
        )
    except (MarketDataError, SolverError, ConventionError) as exc:
        result.warnings.append(f"curve: {exc}")


def _curve_value(
    prepared: Prepared,
    bond: Bond,
    curve: ZeroCurve,
    z_spread: Decimal,
) -> tuple[Decimal, Decimal, bool]:
    frequency = D(bond.compounding_frequency)
    growth = D(1) + D(z_spread) / frequency
    if growth <= 0:
        raise SolverError("z-spread is at or below the compounding singularity")
    dirty = D(0)
    slope = D(0)
    extrapolated = False
    for flow in prepared.flows:
        when = flow.accrual_end if bond.discount_timing == "accrual_end" else flow.payment_date
        if when <= bond.settlement:
            raise MarketDataError("curve discount date is not after settlement")
        base, extra = curve.discount(bond.settlement, when)
        extrapolated = extrapolated or extra
        tenor = year_fraction(curve.day_count, bond.settlement, when)
        spread_df = growth ** (-frequency * tenor)
        pv = flow.amount * base * spread_df
        dirty += pv
        slope += pv * (-tenor / growth)
    return dirty, slope, extrapolated


def _fill_elasticity(
    result: PricedBond,
    bond: Bond,
    demand: DemandFit | None,
    dirty: Decimal,
    slope: Decimal,
    ytm: Decimal,
) -> None:
    if demand is None:
        return
    result.elasticity_slope_per_bp = demand.slope_per_bp
    result.elasticity_r_squared = demand.r_squared
    result.quantity_pct_change_per_bp = percent_change_per_bp(demand)
    try:
        result.price_elasticity = price_elasticity(demand, dirty, slope)
    except MarketDataError as exc:
        result.warnings.append(f"elasticity: {exc}")
        return
    if bond.benchmark_yield is None:
        return
    spread_bps = (ytm - bond.benchmark_yield) * D(10000)
    result.offer_spread_bps = spread_bps
    result.quantity_at_offer = quantity_at(demand, spread_bps)


def _warn_par_gap(result: PricedBond, bond: Bond, accrued: Decimal) -> None:
    if bond.quote_type != "yield":
        return
    if bond.coupon_rate != bond.quote_value:
        return
    if bond.compounding_frequency != bond.frequency:
        return
    if accrued == 0 or result.ex_coupon:
        return
    result.warnings.append(
        "coupon rate equals yield between coupon dates; clean price is not forced "
        "to 100 because accrued interest is linear in the day count while discounting is compound"
    )


def _fast_clean(prepared: Prepared, ytm: Decimal) -> Decimal:
    bond = prepared.bond
    growth = 1.0 + float(ytm) / float(bond.compounding_frequency)
    if growth <= 0.0:
        return prepared.bond.face
    dirty = 0.0
    for flow in prepared.flows:
        t_years = float(flow.period_exponent) / float(bond.frequency)
        dirty += float(flow.amount) * growth ** (-float(bond.compounding_frequency) * t_years)
    return Decimal.from_float(dirty - float(prepared.accrued))


def _current_period(periods: list[Period], settlement: date) -> Period:
    for period in periods:
        if period.accrual_start <= settlement < period.accrual_end:
            return period
    raise ConventionError("settlement is not inside an accrual period")


def _in_ex_window(bond: Bond, calendar: HolidayCalendar, period: Period) -> bool:
    if bond.ex_coupon_days <= 0 or period.payment_date <= bond.settlement:
        return False
    gap = calendar.business_days_between(bond.settlement, period.payment_date)
    return 0 < gap <= bond.ex_coupon_days


def _include(bond: Bond, period: Period) -> bool:
    if bond.discount_timing == "payment_date":
        return period.payment_date > bond.settlement
    return period.accrual_end > bond.settlement


def _accrual_exponents(bond: Bond, periods: list[Period]) -> dict[date, Decimal]:
    cumulative = D(0)
    weights: dict[date, Decimal] = {}
    for period in periods:
        if period.accrual_end <= bond.settlement:
            weights[period.accrual_end] = D(0)
            continue
        cumulative += _remaining_units(bond, period)
        weights[period.accrual_end] = cumulative
    return weights


def _remaining_units(bond: Bond, period: Period) -> Decimal:
    if bond.settlement <= period.accrual_start:
        return period.units
    if bond.settlement >= period.accrual_end:
        return D(0)
    ratio = elapsed_ratio(
        bond.day_count,
        period.accrual_start,
        period.accrual_end,
        bond.settlement,
        frequency=bond.frequency,
        anchor=period.accrual_end,
        end_of_month=bond.end_of_month,
    )
    return period.units * (D(1) - ratio)


def _payment_exponent(bond: Bond, period: Period, accrual_exponent: Decimal) -> Decimal:
    if bond.discount_timing == "accrual_end":
        return accrual_exponent
    lag_start = period.accrual_end if bond.settlement < period.accrual_end else bond.settlement
    lag = year_fraction(
        bond.day_count,
        lag_start,
        period.payment_date,
        frequency=bond.frequency,
        anchor=period.payment_date,
        end_of_month=bond.end_of_month,
    )
    extra = lag * D(bond.frequency)
    if bond.settlement < period.accrual_end:
        return accrual_exponent + extra
    return extra


def _price_bill(
    bond: Bond,
    calendar: HolidayCalendar,
    curve: ZeroCurve | None,
    demand: DemandFit | None,
) -> PricedBond:
    if bond.settlement < bond.dated or bond.settlement >= bond.maturity:
        raise ConventionError("bill settlement must sit on or after dated and strictly before maturity")
    tenor = year_fraction(bond.day_count, bond.settlement, bond.maturity)
    if tenor <= 0:
        raise ConventionError("bill year fraction is not positive")
    ytm, dirty = _bill_quote(bond, tenor)
    growth = D(1) + ytm * tenor
    slope = -dirty * tenor / growth
    second = dirty * D(2) * tenor * tenor / (growth * growth)
    result = PricedBond(
        bond_id=bond.id,
        instrument="bill",
        settlement=bond.settlement,
        settlement_is_business_day=calendar.is_business_day(bond.settlement),
        dirty=dirty,
        clean=dirty,
        accrued=D(0),
        ytm=ytm,
        compounding_frequency=0,
        discount_timing="payment_date",
        cashflows=[
            CashFlow(
                payment_date=bond.maturity,
                accrual_end=bond.maturity,
                amount=bond.face,
                period_exponent=tenor,
                year_fraction=tenor,
            )
        ],
        discount_factors=[dirty / bond.face],
        present_values=[dirty],
    )
    if not result.settlement_is_business_day:
        result.warnings.append("settlement date is not a business day; it was not moved")
    result.macaulay_years = tenor
    result.modified_duration = tenor / growth
    result.convexity = second / dirty
    result.dv01 = -slope * D("0.0001")
    fast_dirty = _fast_bill(bond.face, ytm, tenor)
    result.fast_clean = fast_dirty
    if curve is not None:
        _fill_bill_curve(result, bond, curve, dirty, tenor)
    _fill_elasticity(result, bond, demand, dirty, slope, ytm)
    return result


def _bill_quote(bond: Bond, tenor: Decimal) -> tuple[Decimal, Decimal]:
    if bond.quote_type == "yield":
        ytm = D(bond.quote_value)
        growth = D(1) + ytm * tenor
        if growth <= 0:
            raise SolverError("simple yield discounts through zero")
        return ytm, bond.face / growth
    if bond.quote_type == "discount_rate":
        rate = D(bond.quote_value)
        if rate * tenor >= 1:
            raise SolverError("discount rate prices the bill at or below zero")
        dirty = bond.face * (D(1) - rate * tenor)
        ytm = (bond.face / dirty - D(1)) / tenor
        return ytm, dirty
    if bond.quote_type == "clean_price":
        dirty = _quoted_notional(bond)
        if dirty <= 0 or dirty >= bond.face * D(2):
            raise SolverError("bill price is outside the solvable range")
        ytm = (bond.face / dirty - D(1)) / tenor
        return ytm, dirty
    raise ConventionError(f"unknown bill quote type {bond.quote_type!r}")


def _fast_bill(face: Decimal, ytm: Decimal, tenor: Decimal) -> Decimal:
    growth = 1.0 + float(ytm) * float(tenor)
    return Decimal.from_float(float(face) / growth)


def _fill_bill_curve(
    result: PricedBond,
    bond: Bond,
    curve: ZeroCurve,
    dirty: Decimal,
    tenor: Decimal,
) -> None:
    try:
        base, extra = curve.discount(bond.settlement, bond.maturity)
        result.curve_extrapolated = extra
        frequency = bond.frequency if bond.frequency > 0 else 1
        k = D(frequency)

        def evaluate(spread: Decimal) -> tuple[Decimal, Decimal]:
            growth = D(1) + spread / k
            if growth <= 0:
                raise SolverError("z-spread is at or below the compounding singularity")
            spread_df = growth ** (-k * tenor)
            value = bond.face * base * spread_df
            slope = value * (-tenor / growth)
            scale = bond.face / D(100)
            return value / scale, slope / scale

        zero_value, _ = evaluate(D(0))
        result.curve_dirty = zero_value * (bond.face / D(100))
        result.z_spread = solve_decreasing(
            evaluate,
            dirty / (bond.face / D(100)),
            compounding_frequency=frequency,
        )
        if extra:
            result.warnings.append("curve extrapolation was used past the last pillar")
    except (MarketDataError, SolverError, ConventionError) as exc:
        result.warnings.append(f"curve: {exc}")
