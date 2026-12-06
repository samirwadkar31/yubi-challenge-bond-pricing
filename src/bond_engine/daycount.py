"""Day-count fractions.

Supported conventions
---------------------
ACT/365F, ACT/360
    actual days over a fixed denominator.

ACT/ACT ISDA
    split on calendar-year boundaries, each piece over 365 or 366.

ACT/ACT ICMA
    quasi-coupon periods rolled back from an anchor date. A regular coupon
    period measures exactly ``1 / frequency``.

30/360 US and 30E/360
    the ISDA day-adjustment rules. US keeps a 31st end day when the start day
    is not 30 or 31. European always maps 31 to 30.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from bond_engine.dates import add_months
from bond_engine.errors import ConventionError
from bond_engine.numeric import D

CONVENTIONS = (
    "ACT/365F",
    "ACT/360",
    "ACT/ACT ISDA",
    "ACT/ACT ICMA",
    "30/360 US",
    "30E/360",
)


def year_fraction(
    convention: str,
    start: date,
    end: date,
    *,
    frequency: int | None = None,
    anchor: date | None = None,
    end_of_month: bool = False,
) -> Decimal:
    if convention not in CONVENTIONS:
        raise ConventionError(f"unknown day count {convention!r}")
    if convention == "ACT/365F":
        return Decimal((end - start).days) / Decimal(365)
    if convention == "ACT/360":
        return Decimal((end - start).days) / Decimal(360)
    if convention == "ACT/ACT ISDA":
        return _act_act_isda(start, end)
    if convention == "ACT/ACT ICMA":
        if frequency is None or anchor is None:
            raise ConventionError("ACT/ACT ICMA requires frequency and an anchor date")
        return _icma(start, end, frequency, anchor, end_of_month)
    european = convention == "30E/360"
    return _thirty_360_days(start, end, european=european) / Decimal(360)


def elapsed_ratio(
    convention: str,
    start: date,
    end: date,
    point: date,
    *,
    frequency: int | None = None,
    anchor: date | None = None,
    end_of_month: bool = False,
) -> Decimal:
    """Fraction of [start, end] elapsed by ``point``, in the day-count measure."""
    if point <= start:
        return Decimal(0)
    if point >= end:
        return Decimal(1)
    kwargs = {
        "frequency": frequency,
        "anchor": anchor,
        "end_of_month": end_of_month,
    }
    den = year_fraction(convention, start, end, **kwargs)
    if den == 0:
        raise ConventionError(f"zero-length day-count period {start} to {end}")
    num = year_fraction(convention, start, point, **kwargs)
    return num / den


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _act_act_isda(start: date, end: date) -> Decimal:
    if start == end:
        return Decimal(0)
    sign = Decimal(1)
    if end < start:
        start, end = end, start
        sign = Decimal(-1)
    total = Decimal(0)
    cursor = start
    while cursor < end:
        boundary = date(cursor.year + 1, 1, 1)
        nxt = end if boundary > end else boundary
        days = Decimal((nxt - cursor).days)
        denom = Decimal(366 if _leap(cursor.year) else 365)
        total += days / denom
        cursor = nxt
    return sign * total


def _thirty_360_days(start: date, end: date, *, european: bool) -> Decimal:
    y1, m1, d1 = start.year, start.month, start.day
    y2, m2, d2 = end.year, end.month, end.day
    if european:
        if d1 == 31:
            d1 = 30
        if d2 == 31:
            d2 = 30
    else:
        if d1 == 31:
            d1 = 30
        if d2 == 31 and d1 == 30:
            d2 = 30
    return D(360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1))


def _icma(start: date, end: date, frequency: int, anchor: date, end_of_month: bool) -> Decimal:
    if start == end:
        return Decimal(0)
    sign = Decimal(1)
    if end < start:
        start, end = end, start
        sign = Decimal(-1)
    step = 12 // frequency
    boundaries = [anchor]
    cursor = anchor
    guard = 0
    while cursor > start:
        cursor = add_months(cursor, -step, end_of_month)
        boundaries.append(cursor)
        guard += 1
        if guard > 2400:
            raise ConventionError("ICMA quasi-coupon grid did not reach the start date")
    boundaries.reverse()
    total = Decimal(0)
    freq = Decimal(frequency)
    for left, right in zip(boundaries, boundaries[1:]):
        overlap_start = start if start > left else left
        overlap_end = end if end < right else right
        if overlap_end <= overlap_start:
            continue
        quasi_days = Decimal((right - left).days)
        if quasi_days <= 0:
            raise ConventionError("degenerate ICMA quasi-coupon period")
        total += Decimal((overlap_end - overlap_start).days) / (freq * quasi_days)
    return sign * total
