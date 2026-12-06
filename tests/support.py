"""Put src/ on the path and build term sheets for tests."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from bond_engine.model import Bond  # noqa: E402
from bond_engine.numeric import D  # noqa: E402


def bond(**overrides) -> Bond:
    values = dict(
        id="BOND",
        instrument="coupon_bond",
        face=D(100),
        coupon_rate=D("0.08"),
        frequency=1,
        day_count="30E/360",
        dated=date(2024, 1, 15),
        maturity=date(2026, 1, 15),
        settlement=date(2024, 1, 15),
        business_day_convention="unadjusted",
        end_of_month=False,
        first_coupon=None,
        ex_coupon_days=0,
        discount_timing="accrual_end",
        quote_type="yield",
        quote_value=D("0.08"),
        quote_per="100",
        compounding_frequency=1,
        benchmark_yield=D("0.07"),
    )
    values.update(overrides)
    return Bond(**values)
