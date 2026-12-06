"""Invariant checks. A violation is a string. Empty means the book held."""

from __future__ import annotations

import random
from dataclasses import replace
from decimal import Decimal

from bond_engine.busday import HolidayCalendar
from bond_engine.elasticity import fit_demand, price_elasticity
from bond_engine.errors import BondEngineError
from bond_engine.model import Bond, DemandFit, PricedBond
from bond_engine.numeric import D
from bond_engine.pricer import price_bond


FAST_GAP_PER_100 = D("0.0000005")
YIELD_TOLERANCE = D("1e-9")
PAR_TOLERANCE = D("1e-9")
ELASTICITY_TOLERANCE = D("1e-9")


def check_bond(bond: Bond, priced: PricedBond, calendar: HolidayCalendar) -> list[str]:
    name = bond.id
    if priced.error:
        return [f"{name}: {priced.error}"]
    found: list[str] = []
    if priced.dirty is None or priced.clean is None or priced.accrued is None or priced.ytm is None:
        return [f"{name}: incomplete pricing result"]
    if priced.clean + priced.accrued != priced.dirty:
        found.append(f"{name}: clean + accrued is not the dirty price")
    if priced.dirty <= 0:
        found.append(f"{name}: dirty price is not positive")
    if priced.fast_clean is not None and bond.face != 0:
        gap = abs((priced.fast_clean - priced.clean) / bond.face * D(100))
        if gap > FAST_GAP_PER_100:
            found.append(f"{name}: fast path differs from exact by {gap} per 100")
    found.extend(_round_trip(name, bond, priced, calendar))
    found.extend(_monotone(name, bond, priced, calendar))
    found.extend(_par_theorem(name, bond, priced))
    if priced.price_elasticity is not None and priced.elasticity_slope_per_bp is not None:
        if priced.elasticity_slope_per_bp > 0 and priced.price_elasticity >= 0:
            found.append(f"{name}: demand rises with spread but price elasticity is not negative")
    return found


def elasticity_recovery(seed: int = 11) -> list[str]:
    """A log-linear sample must give the slope back. The slope is chosen here, not looked up."""
    rng = random.Random(seed)
    numerator = rng.randint(5, 40)
    slope = D(numerator) / D(10000)
    intercept = D(14)
    observations = []
    for spread in range(0, 121, 10):
        quantity = (intercept + slope * D(spread)).exp()
        observations.append((D(spread), quantity))
    fit = fit_demand(observations)
    gap = abs(fit.slope_per_bp - slope)
    if gap > ELASTICITY_TOLERANCE:
        return [f"elasticity recovery error {gap} exceeds {ELASTICITY_TOLERANCE}"]
    if fit.r_squared < D("1") - D("1e-12"):
        return [f"elasticity recovery R^2 is {fit.r_squared}"]
    return []


def par_conditions(bond: Bond, priced: PricedBond) -> bool:
    if bond.instrument != "coupon_bond" or bond.discount_timing != "accrual_end":
        return False
    if bond.quote_type != "yield" or bond.coupon_rate != bond.quote_value:
        return False
    if bond.compounding_frequency != bond.frequency or priced.ex_coupon or priced.accrued != 0:
        return False
    expected = D(1)
    for flow in priced.cashflows:
        if flow.period_exponent != expected:
            return False
        expected += 1
    return bool(priced.cashflows)


def _par_theorem(name: str, bond: Bond, priced: PricedBond) -> list[str]:
    if not par_conditions(bond, priced):
        return []
    per_hundred = priced.clean / bond.face * D(100)
    gap = abs(per_hundred - D(100))
    if gap > PAR_TOLERANCE:
        return [f"{name}: coupon-date par theorem missed by {gap} per 100"]
    return []


def _round_trip(name: str, bond: Bond, priced: PricedBond, calendar: HolidayCalendar) -> list[str]:
    per_hundred = priced.clean / bond.face * D(100)
    if bond.instrument == "bill":
        clone = replace(bond, quote_type="clean_price", quote_value=per_hundred, quote_per="100")
    else:
        clone = replace(bond, quote_type="clean_price", quote_value=per_hundred, quote_per="100")
    try:
        again = price_bond(clone, calendar)
    except BondEngineError as exc:
        return [f"{name}: yield round trip failed ({exc})"]
    if again.ytm is None or abs(again.ytm - priced.ytm) > YIELD_TOLERANCE:
        return [f"{name}: yield round trip error {again.ytm} versus {priced.ytm}"]
    return []


def _monotone(name: str, bond: Bond, priced: PricedBond, calendar: HolidayCalendar) -> list[str]:
    bumped = priced.ytm + D("0.0001")
    if bond.instrument == "bill":
        growth = D(1) + bumped * priced.cashflows[0].year_fraction
        if growth <= 0:
            return []
    else:
        floor = -D(bond.compounding_frequency) + D("0.001")
        if bumped <= floor:
            return []
    clone = replace(bond, quote_type="yield", quote_value=bumped)
    try:
        higher = price_bond(clone, calendar)
    except BondEngineError as exc:
        return [f"{name}: monotonicity probe failed ({exc})"]
    if higher.dirty >= priced.dirty:
        return [f"{name}: price did not fall when yield rose by 1bp"]
    return []


def demand_sign(fit: DemandFit, dirty: Decimal, slope: Decimal) -> Decimal:
    return price_elasticity(fit, dirty, slope)
