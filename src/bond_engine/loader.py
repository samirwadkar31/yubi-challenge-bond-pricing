"""Load a book from JSON. Conventions live in the file, not in the loader."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from bond_engine.busday import HolidayCalendar
from bond_engine.curve import ZeroCurve, bootstrap_par, curve_from_zeros
from bond_engine.dates import parse_iso
from bond_engine.daycount import CONVENTIONS
from bond_engine.elasticity import fit_demand
from bond_engine.errors import BondEngineError, ConventionError, MarketDataError
from bond_engine.model import Bond, DemandFit
from bond_engine.numeric import D

BUSINESS_DAYS = (
    "unadjusted",
    "following",
    "modified_following",
    "preceding",
    "modified_preceding",
)


@dataclass(frozen=True)
class Book:
    calendar: HolidayCalendar
    curve: ZeroCurve
    demand: DemandFit
    bonds: tuple[Bond, ...]
    as_of: date


def load_book(path: str | Path) -> Book:
    location = Path(path)
    if location.is_dir():
        location = location / "book.json"
    if not location.is_file():
        raise MarketDataError(f"book not found at {location}")
    payload = json.loads(location.read_text(encoding="utf-8"), parse_float=Decimal)
    if payload.get("schema_version") != 1:
        raise MarketDataError("schema_version must be 1")
    calendar = _calendar(payload.get("calendar") or {})
    curve = _curve(payload["curve"])
    observations = [
        (_dec(row["spread_bps"], "spread_bps"), _dec(row["quantity"], "quantity"))
        for row in payload["demand"]["observations"]
    ]
    demand = fit_demand(observations)
    bonds = tuple(_bond(row, index) for index, row in enumerate(payload["bonds"]))
    if not bonds:
        raise MarketDataError("book contains no bonds")
    return Book(calendar, curve, demand, bonds, curve.as_of)


def _calendar(payload: dict) -> HolidayCalendar:
    weekends = tuple(int(day) for day in payload.get("weekends", [5, 6]))
    holidays = {parse_iso(value) for value in payload.get("holidays", [])}
    return HolidayCalendar(holidays, weekends)


def _curve(payload: dict) -> ZeroCurve:
    as_of = parse_iso(payload["as_of"])
    day_count = payload["day_count"]
    if day_count not in CONVENTIONS or day_count == "ACT/ACT ICMA":
        raise MarketDataError("curve day count must be a non-ICMA convention")
    frequency = int(payload["compounding_frequency"])
    if "par_yields" in payload:
        pillars = [
            (parse_iso(row["maturity"]), _dec(row["rate"], "par rate"))
            for row in payload["par_yields"]
        ]
        return bootstrap_par(as_of, day_count, frequency, pillars)
    if "zeros" in payload:
        pillars = [
            (parse_iso(row["date"]), _dec(row["rate"], "zero rate")) for row in payload["zeros"]
        ]
        return curve_from_zeros(as_of, day_count, frequency, pillars)
    raise MarketDataError("curve needs par_yields or zeros")


def _bond(row: dict, index: int) -> Bond:
    label = str(row.get("id") or f"row-{index}")
    try:
        instrument = row["instrument"]
        if instrument not in ("coupon_bond", "bill"):
            raise ConventionError("instrument must be coupon_bond or bill")
        day_count = row["day_count"]
        if day_count not in CONVENTIONS:
            raise ConventionError(f"unknown day count {day_count}")
        convention = row.get("business_day_convention", "unadjusted")
        if convention not in BUSINESS_DAYS:
            raise ConventionError(f"unknown business-day convention {convention}")
        timing = row.get("discount_timing", "accrual_end")
        quote = row["quote"]
        first = row.get("first_coupon")
        benchmark = row.get("benchmark_yield")
        frequency = int(row.get("frequency", 1))
        compounding = quote.get("compounding_frequency", frequency)
        return Bond(
            id=label,
            instrument=instrument,
            face=_dec(row["face"], "face"),
            coupon_rate=_dec(row.get("coupon_rate", "0"), "coupon_rate"),
            frequency=frequency,
            day_count=day_count,
            dated=parse_iso(row["dated"]),
            maturity=parse_iso(row["maturity"]),
            settlement=parse_iso(row["settlement"]),
            business_day_convention=convention,
            end_of_month=bool(row.get("end_of_month", False)),
            first_coupon=parse_iso(first) if first else None,
            ex_coupon_days=int(row.get("ex_coupon_days", 0)),
            discount_timing=timing,
            quote_type=quote["type"],
            quote_value=_dec(quote["value"], "quote"),
            quote_per=str(quote.get("per", "100")),
            compounding_frequency=int(compounding),
            benchmark_yield=_dec(benchmark, "benchmark_yield") if benchmark is not None else None,
        )
    except (KeyError, TypeError, ValueError, BondEngineError) as exc:
        raise ConventionError(f"bond {label}: {exc}") from exc


def _dec(value: object, label: str) -> Decimal:
    if isinstance(value, float) or isinstance(value, bool):
        raise ConventionError(f"{label} must not be a binary float or boolean")
    try:
        return D(value)
    except Exception as exc:
        raise ConventionError(f"{label} is not a decimal") from exc
