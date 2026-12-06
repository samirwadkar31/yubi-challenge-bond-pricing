"""One-command orchestration: price, prove invariants, measure, write artifacts."""

from __future__ import annotations

import platform
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bond_engine.checks import check_bond, elasticity_recovery
from bond_engine.elasticity import percent_change_per_bp
from bond_engine.errors import BondEngineError
from bond_engine.loader import Book, load_book
from bond_engine.model import Bond, PricedBond
from bond_engine.numeric import money_str, yield_str
from bond_engine.pricer import discount_cashflows, prepare_coupon, price_bond
from bond_engine.report import render_report
from bond_engine.serialize import dump_json
from bond_engine.synthetic import stress_bonds


def execute(source: str, output: str, stress: int, seed: int) -> int:
    book = load_book(source)
    priced = [_price_safely(bond, book) for bond in book.bonds]
    violations: list[str] = []
    for bond, result in zip(book.bonds, priced):
        if result.error:
            violations.append(f"{bond.id}: {result.error}")
            continue
        violations.extend(check_bond(bond, result, book.calendar))
    generated = stress_bonds(stress, seed)
    calendar = book.calendar
    for bond in generated:
        try:
            result = price_bond(bond, calendar)
        except BondEngineError as exc:
            violations.append(f"{bond.id}: {exc}")
            continue
        violations.extend(check_bond(bond, result, calendar))
    violations.extend(elasticity_recovery(seed))
    violations.extend(_parallel_agreement(book))
    benchmark = _benchmark(book, priced, stress)
    payload = _payload(book, priced, violations, benchmark, stress, seed)
    destination = Path(output)
    destination.mkdir(parents=True, exist_ok=True)
    dump_json(destination / "results.json", payload)
    dump_json(destination / "benchmark.json", payload["benchmark"])
    (destination / "report.html").write_text(render_report(payload), encoding="utf-8")
    _print_summary(payload)
    return 1 if violations else 0


def _price_safely(bond: Bond, book: Book) -> PricedBond:
    try:
        return price_bond(bond, book.calendar, book.curve, book.demand)
    except BondEngineError as exc:
        return PricedBond(
            bond_id=bond.id,
            instrument=bond.instrument,
            settlement=bond.settlement,
            settlement_is_business_day=False,
            error=str(exc),
        )


def _parallel_agreement(book: Book) -> list[str]:
    sample = list(book.bonds[:6])

    def one(bond: Bond) -> str:
        result = price_bond(bond, book.calendar, book.curve, book.demand)
        return money_str(result.clean) if result.clean is not None else "error"

    sequential = [one(bond) for bond in sample]
    with ThreadPoolExecutor(max_workers=2) as pool:
        parallel = list(pool.map(one, sample))
    if sequential != parallel:
        return ["parallel pricing diverged from sequential pricing"]
    return []


def _benchmark(book: Book, priced: list[PricedBond], stress: int) -> dict:
    host = next(
        (item for item in zip(book.bonds, priced) if item[0].instrument == "coupon_bond" and not item[1].error),
        None,
    )
    if host is None:
        return {"status": "no coupon bond to benchmark"}
    bond, result = host
    prepared = prepare_coupon(bond, book.calendar)
    ytm = result.ytm
    exact_samples = _latencies(
        lambda: discount_cashflows(prepared.flows, ytm, bond.frequency, bond.compounding_frequency),
        300,
    )
    fast_samples = _latencies(lambda: _fast_once(prepared, ytm), 300)
    exact_rate = _throughput(
        lambda: discount_cashflows(prepared.flows, ytm, bond.frequency, bond.compounding_frequency),
        800,
    )
    fast_rate = _throughput(lambda: _fast_once(prepared, ytm), 800)
    end_to_end = _throughput(lambda: price_bond(bond, book.calendar, book.curve, book.demand), 40)
    gaps = [
        abs((item.fast_clean - item.clean) / bond_i.face * 100)
        for bond_i, item in zip(book.bonds, priced)
        if item.fast_clean is not None and item.clean is not None and not item.error
    ]
    thread_ratio = _thread_ratio(book)
    return {
        "bond_id": bond.id,
        "exact_hot_p50_us": round(_percentile(exact_samples, 0.50) * 1_000_000, 2),
        "exact_hot_p99_us": round(_percentile(exact_samples, 0.99) * 1_000_000, 2),
        "fast_hot_p50_us": round(_percentile(fast_samples, 0.50) * 1_000_000, 2),
        "fast_hot_p99_us": round(_percentile(fast_samples, 0.99) * 1_000_000, 2),
        "exact_discounts_per_second": round(exact_rate, 1),
        "fast_discounts_per_second": round(fast_rate, 1),
        "hot_path_speedup": round(fast_rate / exact_rate, 2) if exact_rate else None,
        "end_to_end_exact_per_second": round(end_to_end, 1),
        "max_fast_gap_per_100": money_str(max(gaps)) if gaps else None,
        "thread_workers_2_vs_1": thread_ratio,
        "latency_samples": 300,
        "stress_bonds_checked": stress,
        "note": (
            "Hot path is discounting a prepared schedule. End-to-end rebuilds the schedule, "
            "fits no demand (the fit is once per book), and prices from the curve. "
            "Workers=2 is a correctness check under the GIL, not a speed claim."
        ),
    }


def _fast_once(prepared, ytm) -> float:
    bond = prepared.bond
    growth = 1.0 + float(ytm) / float(bond.compounding_frequency)
    dirty = 0.0
    for flow in prepared.flows:
        t_years = float(flow.period_exponent) / float(bond.frequency)
        dirty += float(flow.amount) * growth ** (-float(bond.compounding_frequency) * t_years)
    return dirty


def _latencies(function, count: int) -> list[float]:
    for _ in range(20):
        function()
    samples = []
    for _ in range(count):
        start = time.perf_counter()
        function()
        samples.append(time.perf_counter() - start)
    return samples


def _throughput(function, count: int) -> float:
    for _ in range(5):
        function()
    start = time.perf_counter()
    for _ in range(count):
        function()
    elapsed = time.perf_counter() - start
    return count / elapsed if elapsed else 0.0


def _thread_ratio(book: Book) -> float | None:
    bonds = list(book.bonds)

    def batch() -> None:
        for bond in bonds:
            price_bond(bond, book.calendar, book.curve, book.demand)

    def threaded() -> None:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda bond: price_bond(bond, book.calendar, book.curve, book.demand), bonds))

    sequential = _throughput(batch, 6)
    parallel = _throughput(threaded, 6)
    if sequential == 0:
        return None
    return round(parallel / sequential, 3)


def _percentile(samples: list[float], probability: float) -> float:
    ordered = sorted(samples)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * probability))))
    return ordered[index]


def _payload(book: Book, priced: list[PricedBond], violations: list[str], benchmark: dict, stress: int, seed: int) -> dict:
    return {
        "schema_version": 1,
        "problem": "Problem 1 - High-Precision Bond Pricing Engine",
        "candidate": "Mansi Kapse",
        "institution": "Vellore Institute of Technology, Bhopal",
        "roll_number": "ROLL_NUMBER_PENDING",
        "environment": {
            "python": sys.version.replace("\n", " "),
            "platform": platform.platform(),
            "implementation": platform.python_implementation(),
        },
        "curve_as_of": book.as_of.isoformat(),
        "demand": {
            "observations": book.demand.observations,
            "slope_per_bp": yield_str(book.demand.slope_per_bp),
            "r_squared": yield_str(book.demand.r_squared),
            "quantity_percent_change_per_bp": yield_str(percent_change_per_bp(book.demand)),
        },
        "checks": {
            "passed": not violations,
            "stress_bonds": stress,
            "stress_seed": seed,
            "violations": violations,
        },
        "benchmark": benchmark,
        "bonds": [
            _bond_dict(result, bond.face) for bond, result in zip(book.bonds, priced)
        ],
    }


def _bond_dict(result: PricedBond, face) -> dict:
    row = {
        "id": result.bond_id,
        "instrument": result.instrument,
        "settlement": result.settlement.isoformat(),
        "settlement_is_business_day": result.settlement_is_business_day,
        "error": result.error,
        "warnings": result.warnings,
        "ex_coupon": result.ex_coupon,
        "discount_timing": result.discount_timing,
        "yield": yield_str(result.ytm) if result.ytm is not None else None,
        "yield_compounding_frequency": result.compounding_frequency,
        "dirty": money_str(result.dirty) if result.dirty is not None else None,
        "clean": money_str(result.clean) if result.clean is not None else None,
        "accrued": money_str(result.accrued) if result.accrued is not None else None,
        "macaulay_years": yield_str(result.macaulay_years) if result.macaulay_years is not None else None,
        "modified_duration": yield_str(result.modified_duration) if result.modified_duration is not None else None,
        "convexity": yield_str(result.convexity) if result.convexity is not None else None,
        "dv01": money_str(result.dv01) if result.dv01 is not None else None,
        "curve_dirty": money_str(result.curve_dirty) if result.curve_dirty is not None else None,
        "z_spread": yield_str(result.z_spread) if result.z_spread is not None else None,
        "curve_extrapolated": result.curve_extrapolated,
        "price_elasticity": yield_str(result.price_elasticity) if result.price_elasticity is not None else None,
        "elasticity_slope_per_bp": yield_str(result.elasticity_slope_per_bp) if result.elasticity_slope_per_bp is not None else None,
        "elasticity_r_squared": yield_str(result.elasticity_r_squared) if result.elasticity_r_squared is not None else None,
        "offer_spread_bps": yield_str(result.offer_spread_bps) if result.offer_spread_bps is not None else None,
        "quantity_at_offer": money_str(result.quantity_at_offer) if result.quantity_at_offer is not None else None,
        "quantity_percent_change_per_bp": (
            yield_str(result.quantity_pct_change_per_bp) if result.quantity_pct_change_per_bp is not None else None
        ),
        "fast_clean": money_str(result.fast_clean) if result.fast_clean is not None else None,
        "cashflows": [
            {
                "payment_date": flow.payment_date.isoformat(),
                "accrual_end": flow.accrual_end.isoformat(),
                "amount": money_str(flow.amount),
                "period_exponent": yield_str(flow.period_exponent),
                "year_fraction": yield_str(flow.year_fraction),
                "discount_factor": yield_str(df),
                "present_value": money_str(pv),
            }
            for flow, df, pv in zip(result.cashflows, result.discount_factors, result.present_values)
        ],
    }
    if face not in (None, 0) and result.clean is not None and result.dirty is not None and result.accrued is not None:
        row["clean_per_100"] = money_str(result.clean / face * 100)
        row["dirty_per_100"] = money_str(result.dirty / face * 100)
        row["accrued_per_100"] = money_str(result.accrued / face * 100)
        if result.dv01 is not None:
            row["dv01_per_100"] = money_str(result.dv01 / face * 100)
    return row


def _print_summary(payload: dict) -> None:
    checks = payload["checks"]
    benchmark = payload["benchmark"]
    print(payload["problem"])
    print(f"{payload['candidate']} | {payload['institution']}")
    print(f"invariants {'PASSED' if checks['passed'] else 'FAILED'}  stress={checks['stress_bonds']} seed={checks['stress_seed']}")
    if not checks["passed"]:
        for item in checks["violations"][:12]:
            print(f"  - {item}")
    print(
        "hot path exact p50/p99 us "
        f"{benchmark.get('exact_hot_p50_us')} / {benchmark.get('exact_hot_p99_us')}  "
        f"fast p50/p99 us {benchmark.get('fast_hot_p50_us')} / {benchmark.get('fast_hot_p99_us')}  "
        f"speedup {benchmark.get('hot_path_speedup')}"
    )
    print(f"{'id':<22} {'clean/100':>12} {'yield':>12} {'dv01':>14} {'eta':>12}")
    for bond in payload["bonds"]:
        print(
            f"{bond['id']:<22} {str(bond.get('clean_per_100')):>12} {str(bond.get('yield')):>12} "
            f"{str(bond.get('dv01')):>14} {str(bond.get('price_elasticity')):>12}"
        )
