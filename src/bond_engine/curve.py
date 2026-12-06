"""Discount curves from zero rates or from a regular par-yield pillar set.

Par bootstrap requires a pillar on every coupon date of the longest
benchmark. A gap is an error. Zeros are periodically compounded and
interpolated linearly in year-fraction time. Outside the pillar range the
end zero is held flat and the result is marked extrapolated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bond_engine.dates import add_months
from bond_engine.daycount import year_fraction
from bond_engine.errors import MarketDataError
from bond_engine.numeric import D


@dataclass(frozen=True)
class ZeroCurve:
    as_of: date
    day_count: str
    compounding_frequency: int
    tenors: tuple[Decimal, ...]
    zeros: tuple[Decimal, ...]

    def discount(self, start: date, end: date) -> tuple[Decimal, bool]:
        if end <= start:
            raise MarketDataError("discount end date must be after the start date")
        if start < self.as_of:
            raise MarketDataError("cannot discount from before the curve as-of date")
        to_end, extra_end = self._zero_at(self._time(self.as_of, end))
        if start == self.as_of:
            return _df(to_end, self._time(self.as_of, end), self.compounding_frequency), extra_end
        to_start, extra_start = self._zero_at(self._time(self.as_of, start))
        df_end = _df(to_end, self._time(self.as_of, end), self.compounding_frequency)
        df_start = _df(to_start, self._time(self.as_of, start), self.compounding_frequency)
        if df_start == 0:
            raise MarketDataError("degenerate discount factor on the settlement date")
        return df_end / df_start, extra_end or extra_start

    def _time(self, start: date, end: date) -> Decimal:
        return year_fraction(self.day_count, start, end)

    def _zero_at(self, tenor: Decimal) -> tuple[Decimal, bool]:
        if tenor >= self.tenors[-1]:
            return self.zeros[-1], tenor > self.tenors[-1]
        if tenor <= self.tenors[0]:
            # Inside the front stub the shortest zero is applied. That is not
            # long-end extrapolation.
            return self.zeros[0], False
        for left in range(len(self.tenors) - 1):
            t0 = self.tenors[left]
            t1 = self.tenors[left + 1]
            if t0 <= tenor <= t1:
                span = t1 - t0
                weight = (tenor - t0) / span
                zero = self.zeros[left] + weight * (self.zeros[left + 1] - self.zeros[left])
                return zero, False
        raise MarketDataError("tenor interpolation failed")


def curve_from_zeros(
    as_of: date,
    day_count: str,
    compounding_frequency: int,
    pillars: list[tuple[date, Decimal]],
) -> ZeroCurve:
    if compounding_frequency <= 0:
        raise MarketDataError("curve compounding frequency must be positive")
    if not pillars:
        raise MarketDataError("curve has no pillars")
    ordered = sorted(pillars, key=lambda item: item[0])
    tenors: list[Decimal] = []
    zeros: list[Decimal] = []
    for pillar_date, zero in ordered:
        if pillar_date <= as_of:
            raise MarketDataError("a zero pillar is not after the curve as-of date")
        tenor = year_fraction(day_count, as_of, pillar_date)
        if tenor <= 0:
            raise MarketDataError("zero pillar has a non-positive year fraction")
        if tenors and tenor <= tenors[-1]:
            raise MarketDataError("zero pillars are not strictly increasing in time")
        tenors.append(tenor)
        zeros.append(zero)
    return ZeroCurve(as_of, day_count, compounding_frequency, tuple(tenors), tuple(zeros))


def bootstrap_par(
    as_of: date,
    day_count: str,
    compounding_frequency: int,
    par_yields: list[tuple[date, Decimal]],
) -> ZeroCurve:
    """Bootstrap discount factors from par bonds that pay on a regular grid.

    Each benchmark is assumed to settle on ``as_of`` with accrued interest of
    zero, which means ``as_of`` is a coupon date and rolling backward from the
    maturity by the coupon step lands on ``as_of``.
    """
    if compounding_frequency not in (1, 2, 4, 12):
        raise MarketDataError("par bootstrap supports compounding frequency 1, 2, 4, or 12")
    if not par_yields:
        raise MarketDataError("par curve has no pillars")
    step = 12 // compounding_frequency
    ordered = sorted(par_yields, key=lambda item: item[0])
    discount_by_date: dict[date, Decimal] = {}
    for maturity, par_rate in ordered:
        if par_rate <= D("-0.5"):
            raise MarketDataError("par yield is too low to bootstrap")
        coupon_dates = _grid_back_to_as_of(as_of, maturity, step)
        missing = [day for day in coupon_dates[:-1] if day not in discount_by_date]
        if missing:
            raise MarketDataError(
                "par curve gap at "
                + ", ".join(day.isoformat() for day in missing)
                + "; supply a pillar on every coupon date of each longer benchmark"
            )
        per_hundred = D(100) * par_rate / D(compounding_frequency)
        known = sum(per_hundred * discount_by_date[day] for day in coupon_dates[:-1])
        final_cash = D(100) + per_hundred
        if final_cash <= 0:
            raise MarketDataError("par bond redemption cash flow is not positive")
        last_df = (D(100) - known) / final_cash
        if last_df <= 0:
            raise MarketDataError(f"bootstrapped discount factor is not positive at {maturity}")
        discount_by_date[maturity] = last_df
    pillars: list[tuple[date, Decimal]] = []
    for maturity, df in sorted(discount_by_date.items()):
        tenor = year_fraction(day_count, as_of, maturity)
        zero = _zero_from_df(df, tenor, compounding_frequency)
        pillars.append((maturity, zero))
    curve = curve_from_zeros(as_of, day_count, compounding_frequency, pillars)
    for maturity, df in discount_by_date.items():
        rebuilt, _ = curve.discount(as_of, maturity)
        if abs(rebuilt - df) > D("1e-12"):
            raise MarketDataError("bootstrapped zero does not rebuild its discount factor")
    return curve


def _grid_back_to_as_of(as_of: date, maturity: date, step: int) -> list[date]:
    dates: list[date] = []
    cursor = maturity
    guard = 0
    while cursor > as_of:
        dates.append(cursor)
        cursor = add_months(cursor, -step, False)
        guard += 1
        if guard > 600:
            raise MarketDataError("par benchmark schedule is unreasonably long")
    if cursor != as_of:
        raise MarketDataError(
            f"benchmark maturity {maturity.isoformat()} is not on a regular grid from {as_of.isoformat()}"
        )
    dates.reverse()
    return dates


def _df(zero: Decimal, tenor: Decimal, frequency: int) -> Decimal:
    growth = D(1) + zero / D(frequency)
    if growth <= 0:
        raise MarketDataError("curve zero implies a non-positive discount base")
    return growth ** (-D(frequency) * tenor)


def _zero_from_df(df: Decimal, tenor: Decimal, frequency: int) -> Decimal:
    if df <= 0 or tenor <= 0:
        raise MarketDataError("cannot invert a non-positive discount factor")
    base = df ** (-D(1) / (D(frequency) * tenor))
    return D(frequency) * (base - D(1))
