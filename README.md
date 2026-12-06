# Problem 1 - High-Precision Bond Pricing Engine

Mansi Kapse, Vellore Institute of Technology, Bhopal.

One command builds and prices the sample book, checks invariants on that book and on 60 seeded bonds, and prints the sheet. It finishes in a few seconds.

```bash
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```

That is the one graded command. `&&` ties the build and the run into that single instruction: the container runs only if the image builds. It prints the sheet and exits. There is no separate web app.

Runtime dependencies: none. The image is `python:3.12.10-slim-bookworm`. Tests use the standard library. Nothing is installed with pip, so the container cannot fail on an unpinned package.

## What the command does

1. Read `data/sample/book.json`: holiday calendar, par-yield pillars, demand observations, term sheets.
2. Bootstrap a discount curve. A missing coupon date on a longer benchmark is an error, not a guessed zero.
3. Fit `ln Q = a + b * spread_bps` by least squares.
4. Price each bond with `Decimal`. Build the schedule once, then discount.
5. Re-solve the yield from the clean price, bump the yield by 1bp, and compare a float discount loop.
6. Repeat those identities on 60 bonds generated from seed 7. No price in that set is stored in the repo.
7. Write `out/results.json`, `out/benchmark.json`, and `out/report.html`. Exit 1 if any identity fails.

Replace `data/sample/book.json`, or pass another directory to `--input`. The code path does not branch on bond id.

## Layout

```text
README.md
SUBMISSION.md
Dockerfile
pyproject.toml          # requires-python 3.12, dependencies = []
Makefile                # runs the same Docker command
src/bond_engine/        # calendar, day count, schedule, curve, solver, pricer
tests/                  # unit, edge, and invariant tests
data/sample/book.json   # input, not an answer key
```

## Pricing model

Regular coupon = face * rate / frequency, discount weight 1. A stub pays face * rate * year fraction. Discount factor:

```text
DF = (1 + y/k) ^ (-k * t)
```

`k` is the quote's compounding frequency. `t` is the sum of period weights divided by the coupon frequency. Accrual dates are unadjusted. Payment dates take the business-day convention. Default entitlement follows the accrual date, so a holiday moves the cash date and does not move the par grid.

Day counts: `ACT/365F`, `ACT/360`, `ACT/ACT ISDA`, `ACT/ACT ICMA`, `30/360 US`, `30E/360`.

On a coupon date, if the coupon rate equals the yield and the compounding frequency equals the coupon frequency, the clean price per 100 is 100. Between coupon dates it is not forced to 100. Accrued interest is linear in the day count; discounting is compound. `PAR-BETWEEN-COUPONS` in the sample is the demonstration: clean price 99.923 per 100, and the report says so.

Price elasticity of demand is not duration. Duration comes from `dP/dy`. Elasticity comes from the fitted demand slope chained through that derivative, and it is negative when buyers want more bonds as the spread rises.

Bills use simple yield, `P = face / (1 + y t)`.

## Book schema

`schema_version` must be 1. A bond needs `instrument` (`coupon_bond` or `bill`), `face`, `coupon_rate`, `frequency`, `day_count`, `dated`, `maturity`, `settlement`, and `quote`. Quote types are `yield`, `clean_price` (per 100 unless `per` is `face`), and `discount_rate` for bills. Optional fields: `first_coupon`, `end_of_month`, `ex_coupon_days`, `business_day_convention`, `discount_timing` (`accrual_end` or `payment_date`), `benchmark_yield`. The curve is either `par_yields` on a regular grid or explicit `zeros`. Rates are JSON strings or JSON numbers; binary floats are rejected in Python call sites.

## Invariants the tests lock

- `clean + accrued = dirty`
- dirty price falls when yield rises 1bp
- yield round-trip within 1e-9
- coupon-date par theorem within 1e-9 per 100, including `ACT/365F`
- halfway 8% annual bond matches `108 / sqrt(1.08)` and is not reported as par
- ex-coupon removes exactly the discounted coupon
- flat 8% par curve prices an 8% par bond at 100 and a z-spread under 1e-8
- a gapped par curve is rejected
- 30/360 US and 30E/360 disagree on 15 Jan to 31 Jan (16/360 versus 15/360)
- bond id does not affect the price
- float path within 1e-13 per 100 on the sample
- two threads match sequential cleans
