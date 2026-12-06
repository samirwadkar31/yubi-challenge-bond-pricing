"""Month arithmetic shared by schedules and ICMA quasi-coupon grids."""

from __future__ import annotations

import calendar as calendar_mod
from datetime import date


def add_months(day: date, months: int, end_of_month: bool) -> date:
    """Move by whole months.

    When ``end_of_month`` is set, the result is the last calendar day of the
    destination month. The flag is part of the term sheet; it is not inferred
    from the current day, so a February month-end does not pin later dates to
    the 28th.
    """
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last = calendar_mod.monthrange(year, month)[1]
    if end_of_month:
        resolved = last
    else:
        resolved = min(day.day, last)
    return date(year, month, resolved)


def parse_iso(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid ISO date {value!r}") from exc
