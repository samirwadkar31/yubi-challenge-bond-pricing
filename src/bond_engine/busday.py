"""Business-day adjustment.

The calendar is an input (weekend set + holiday set). No holiday list is
compiled into the pricing formulas.
"""

from __future__ import annotations

from datetime import date, timedelta


class HolidayCalendar:
    def __init__(
        self,
        holidays: set[date] | frozenset[date] | None = None,
        weekends: tuple[int, ...] = (5, 6),
    ) -> None:
        self.holidays = frozenset(holidays or ())
        self.weekends = tuple(weekends)

    def is_business_day(self, day: date) -> bool:
        return day.weekday() not in self.weekends and day not in self.holidays

    def adjust(self, day: date, convention: str) -> date:
        if convention == "unadjusted":
            return day
        if convention == "following":
            return self._roll(day, 1, stay_in_month=False)
        if convention == "preceding":
            return self._roll(day, -1, stay_in_month=False)
        if convention == "modified_following":
            rolled = self._roll(day, 1, stay_in_month=False)
            if rolled.month != day.month:
                return self._roll(day, -1, stay_in_month=False)
            return rolled
        if convention == "modified_preceding":
            rolled = self._roll(day, -1, stay_in_month=False)
            if rolled.month != day.month:
                return self._roll(day, 1, stay_in_month=False)
            return rolled
        raise ValueError(f"unknown business-day convention {convention!r}")

    def business_days_between(self, start: date, end: date) -> int:
        """Business days in the half-open interval (start, end]."""
        if end <= start:
            return 0
        count = 0
        cursor = start + timedelta(days=1)
        while cursor <= end:
            if self.is_business_day(cursor):
                count += 1
            cursor += timedelta(days=1)
        return count

    def _roll(self, day: date, step: int, stay_in_month: bool) -> date:
        del stay_in_month
        cursor = day
        guard = 0
        while not self.is_business_day(cursor):
            cursor += timedelta(days=step)
            guard += 1
            if guard > 3660:
                raise ValueError("no business day found within 10 years")
        return cursor
