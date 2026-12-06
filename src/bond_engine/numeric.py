"""Decimal context for money math.

Binary floats are rejected at this boundary. A price that has already been
rounded through IEEE-754 cannot re-enter the exact path.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN, getcontext

getcontext().prec = 42
getcontext().rounding = ROUND_HALF_EVEN

MONEY_QUANTUM = Decimal("1e-12")
YIELD_QUANTUM = Decimal("1e-14")
RATE_QUANTUM = Decimal("1e-14")


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(
            "binary float is not a valid money or rate input; pass str, int, or Decimal"
        )
    if isinstance(value, int) or isinstance(value, str):
        return Decimal(value)
    raise TypeError(f"cannot convert {type(value).__name__} to Decimal")


def money_str(value: Decimal) -> str:
    return _plain(value.quantize(MONEY_QUANTUM))


def yield_str(value: Decimal) -> str:
    return _plain(value.quantize(YIELD_QUANTUM))


def _plain(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"
