"""Safeguarded Newton solver for a strictly decreasing price function.

A Newton step is kept only when it stays inside the bracket. Otherwise the
solver bisects. That is the whole algorithm: fast on a smooth bond, and still
correct when the step would leave the region where the discount factor exists.
"""

from __future__ import annotations

from decimal import Decimal

from bond_engine.errors import SolverError
from bond_engine.numeric import D


def solve_decreasing(
    evaluate,
    target: Decimal,
    *,
    compounding_frequency: int,
    tolerance: Decimal = Decimal("1e-12"),
) -> Decimal:
    """Return y such that evaluate(y)[0] == target.

    ``evaluate`` returns ``(price, dprice_dy)`` and must be strictly decreasing
    in y. ``target`` and ``price`` share a unit (the engine passes per-100).
    """
    floor = -D(compounding_frequency) + D("1e-8")
    lo = floor if floor > D("-0.02") else D("-0.02")
    hi = D("0.15")

    def residual(level: Decimal) -> tuple[Decimal, Decimal]:
        price, slope = evaluate(level)
        return price - target, slope

    for _ in range(48):
        left, _ = residual(lo)
        right, _ = residual(hi)
        if left == 0:
            return lo
        if right == 0:
            return hi
        if left > 0 and right < 0:
            break
        if left > 0 and right > 0:
            hi = hi * 2 + D("0.05")
            if hi > D(5):
                raise SolverError("price stays above the target out to a 500% yield")
        elif left < 0 and right < 0:
            proposed = lo - (hi - lo) - D("0.02")
            if proposed <= floor:
                lo = floor
                left, _ = residual(lo)
                if left < 0:
                    raise SolverError("target price is above the price at the lowest admissible yield")
            else:
                lo = proposed
        else:
            raise SolverError("price is not strictly decreasing in yield; refused to solve")
    else:
        raise SolverError("could not bracket the yield")

    guess = (lo + hi) / 2
    for _ in range(80):
        gap, slope = residual(guess)
        if abs(gap) <= tolerance:
            return guess
        candidate = None
        if slope != 0:
            newton = guess - gap / slope
            if lo < newton < hi:
                candidate = newton
        if candidate is None:
            candidate = (lo + hi) / 2
        gap_new, _ = residual(candidate)
        if gap_new > 0:
            lo = candidate
        elif gap_new < 0:
            hi = candidate
        else:
            return candidate
        if hi - lo <= D("1e-18"):
            return (lo + hi) / 2
        guess = candidate
    raise SolverError("yield solver did not converge")
