"""Demand curve and price elasticity.

Observations are pairs of offered spread (basis points over the benchmark)
and positive quantity. The engine fits

    ln Q = a + b * spread_bps

by ordinary least squares. ``b`` is a property of demand. It is not a
duration. Price elasticity of demand follows by the chain rule through the
bond's own dP/dy:

    eta = (d ln Q / d y) / (d ln P / d y) = (b * 10000) * P / (dP/dy)

Buyer demand rises with spread, so b > 0. Price falls with yield, so dP/dy
< 0 and eta < 0. That sign is the test that duration and elasticity were not
collapsed into one number.
"""

from __future__ import annotations

from decimal import Decimal

from bond_engine.errors import MarketDataError
from bond_engine.model import DemandFit
from bond_engine.numeric import D


def fit_demand(observations: list[tuple[Decimal, Decimal]]) -> DemandFit:
    if len(observations) < 2:
        raise MarketDataError("elasticity fit needs at least two demand observations")
    spreads: list[Decimal] = []
    logs: list[Decimal] = []
    for spread, quantity in observations:
        if quantity <= 0:
            raise MarketDataError("demand quantity must be positive")
        spreads.append(D(spread))
        logs.append(D(quantity).ln())
    count = D(len(spreads))
    mean_x = sum(spreads, D(0)) / count
    mean_y = sum(logs, D(0)) / count
    variance = sum((x - mean_x) ** 2 for x in spreads)
    if variance == 0:
        raise MarketDataError("demand spreads have zero variance; elasticity is unidentified")
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in zip(spreads, logs))
    slope = covariance / variance
    intercept = mean_y - slope * mean_x
    ss_tot = sum((y - mean_y) ** 2 for y in logs)
    ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(spreads, logs))
    if ss_tot == 0:
        r_squared = D(1)
    else:
        r_squared = D(1) - ss_res / ss_tot
    return DemandFit(intercept, slope, r_squared, len(spreads))


def quantity_at(fit: DemandFit, spread_bps: Decimal) -> Decimal:
    return (fit.log_intercept + fit.slope_per_bp * D(spread_bps)).exp()


def price_elasticity(fit: DemandFit, dirty: Decimal, d_dirty_dy: Decimal) -> Decimal:
    if dirty <= 0:
        raise MarketDataError("price elasticity is undefined at a non-positive dirty price")
    if d_dirty_dy == 0:
        raise MarketDataError("price elasticity is undefined when price does not depend on yield")
    return fit.slope_per_bp * D(10000) * dirty / d_dirty_dy


def percent_change_per_bp(fit: DemandFit) -> Decimal:
    """Percent change in quantity for a one basis-point increase in spread."""
    return (fit.slope_per_bp.exp() - D(1)) * D(100)
