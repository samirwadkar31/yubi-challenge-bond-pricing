"""Cash-flow schedules built from a term sheet.

Regular periods pay ``face * coupon_rate / frequency`` and carry discount
weight 1. Stub periods pay ``face * coupon_rate * year_fraction`` and carry
weight ``frequency * year_fraction``. Accrual dates stay unadjusted. Payment
dates take the business-day convention.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from bond_engine.busday import HolidayCalendar
from bond_engine.dates import add_months
from bond_engine.daycount import year_fraction
from bond_engine.errors import ConventionError
from bond_engine.model import Bond, Period
from bond_engine.numeric import D

_FREQUENCIES = (1, 2, 3, 4, 6, 12)


def build_periods(bond: Bond, calendar: HolidayCalendar) -> list[Period]:
    if bond.instrument != "coupon_bond":
        raise ConventionError("schedules are built for coupon bonds")
    if bond.frequency not in _FREQUENCIES:
        raise ConventionError(
            f"frequency {bond.frequency} is not supported; use one of {_FREQUENCIES}"
        )
    if bond.maturity <= bond.dated:
        raise ConventionError("maturity must be after the dated date")
    if bond.face <= 0:
        raise ConventionError("face must be positive")
    if bond.coupon_rate < 0:
        raise ConventionError("negative coupons are rejected")
    step = 12 // bond.frequency
    accrual_ends = _accrual_ends(bond, step)
    periods: list[Period] = []
    previous = bond.dated
    for accrual_end in accrual_ends:
        if accrual_end <= previous:
            raise ConventionError("coupon dates are not strictly increasing")
        regular = add_months(previous, step, bond.end_of_month) == accrual_end
        year_frac = year_fraction(
            bond.day_count,
            previous,
            accrual_end,
            frequency=bond.frequency,
            anchor=accrual_end,
            end_of_month=bond.end_of_month,
        )
        if year_frac <= 0:
            raise ConventionError(f"non-positive accrual fraction {previous} to {accrual_end}")
        if regular:
            coupon = bond.face * bond.coupon_rate / D(bond.frequency)
            units = Decimal(1)
        else:
            coupon = bond.face * bond.coupon_rate * year_frac
            units = year_frac * D(bond.frequency)
        payment = calendar.adjust(accrual_end, bond.business_day_convention)
        periods.append(
            Period(
                accrual_start=previous,
                accrual_end=accrual_end,
                payment_date=payment,
                regular=regular,
                coupon=coupon,
                units=units,
            )
        )
        previous = accrual_end
    if periods[-1].accrual_end != bond.maturity:
        raise ConventionError("schedule did not finish on the maturity date")
    return periods


def _accrual_ends(bond: Bond, step: int) -> list[date]:
    if bond.first_coupon is None:
        ends: list[date] = []
        cursor = bond.maturity
        while cursor > bond.dated:
            ends.append(cursor)
            cursor = add_months(cursor, -step, bond.end_of_month)
        ends.reverse()
        return ends
    if not bond.dated < bond.first_coupon <= bond.maturity:
        raise ConventionError("first coupon must sit strictly after dated and on or before maturity")
    ends = [bond.first_coupon]
    if bond.first_coupon == bond.maturity:
        return ends
    cursor = bond.first_coupon
    while True:
        nxt = add_months(cursor, step, bond.end_of_month)
        if nxt >= bond.maturity:
            break
        ends.append(nxt)
        cursor = nxt
    if ends[-1] != bond.maturity:
        ends.append(bond.maturity)
    return ends
