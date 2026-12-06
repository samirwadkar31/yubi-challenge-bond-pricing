"""Seeded term sheets. Prices are computed, never stored."""

from __future__ import annotations

import random
from datetime import date, timedelta

from bond_engine.dates import add_months
from bond_engine.model import Bond
from bond_engine.numeric import D

DAY_COUNTS = (
    "ACT/365F",
    "ACT/360",
    "ACT/ACT ISDA",
    "ACT/ACT ICMA",
    "30/360 US",
    "30E/360",
)


def stress_bonds(count: int, seed: int) -> list[Bond]:
    rng = random.Random(seed)
    bonds = [_par_bond(freq, index) for index, freq in enumerate((1, 2, 4))]
    while len(bonds) < count:
        bonds.append(_random_bond(rng, len(bonds)))
    return bonds


def _par_bond(frequency: int, index: int) -> Bond:
    step = 12 // frequency
    dated = date(2023, 6, 15)
    maturity = add_months(dated, step * (6 + index), False)
    settlement = add_months(dated, step * 2, False)
    rate = D("0.068") + D(index) / D(1000)
    day_count = "ACT/365F" if frequency == 4 else "ACT/ACT ICMA" if frequency == 2 else "30E/360"
    return Bond(
        id=f"PAR-{frequency}",
        instrument="coupon_bond",
        face=D(10_000_000),
        coupon_rate=rate,
        frequency=frequency,
        day_count=day_count,
        dated=dated,
        maturity=maturity,
        settlement=settlement,
        business_day_convention="unadjusted",
        end_of_month=False,
        first_coupon=None,
        ex_coupon_days=0,
        discount_timing="accrual_end",
        quote_type="yield",
        quote_value=rate,
        quote_per="100",
        compounding_frequency=frequency,
        benchmark_yield=rate - D("0.004"),
    )


def _random_bond(rng: random.Random, index: int) -> Bond:
    frequency = rng.choice((1, 2, 4))
    step = 12 // frequency
    periods = rng.randint(3, 12)
    dated = date(2024, 1, 15)
    maturity = add_months(dated, step * periods, False)
    boundary = add_months(dated, step * rng.randint(0, periods - 1), False)
    settlement = boundary + timedelta(days=rng.randint(0, 4))
    if settlement >= maturity:
        settlement = boundary
    rate = D(rng.randint(0, 1100)) / D(10000)
    ytm = D(rng.randint(-30, 1400)) / D(10000)
    return Bond(
        id=f"SYN-{index}",
        instrument="coupon_bond",
        face=D(rng.choice((100, 1_000, 5_000_000))),
        coupon_rate=rate,
        frequency=frequency,
        day_count=rng.choice(DAY_COUNTS),
        dated=dated,
        maturity=maturity,
        settlement=settlement,
        business_day_convention="unadjusted",
        end_of_month=False,
        first_coupon=None,
        ex_coupon_days=0,
        discount_timing="accrual_end",
        quote_type="yield",
        quote_value=ytm,
        quote_per="100",
        compounding_frequency=frequency,
        benchmark_yield=ytm - D("0.0025"),
    )
