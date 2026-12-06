Submission Header: Problem 1 - High-Precision Bond Pricing Engine

Candidate Name: Mansi Kapse

Institution & Roll Identifier: Vellore Institute of Technology, Bhopal | ROLL_NUMBER_PENDING

GitHub Repository Link: https://github.com/samirwadkar31/yubi-challenge-bond-pricing

Target Commit Hash: the SHA from git rev-parse HEAD at submission.

1. Problem Definition

Input is a term sheet and a market: day count, coupon grid, stubs, holidays, a par curve, and demand observations. Output is a deterministic price, cash-flow schedule, yield and risk, z-spread, and price elasticity of demand. Bond ids are not answers. A hidden book uses the same path as the sample.

2. Solution Approach with usecase

The caller supplies book.json and runs one command. The engine bootstraps the curve, fits ln Q = a + b * spread, prices each bond, and re-checks identities on that book and on 60 seeded bonds. It writes results.json, benchmark.json, and report.html.
Decision: Decimal is the price of record. A float loop only cross-checks it. Discounting is DF = (1+y/k)^(-k t). We do not use a shortcut that forces every par bond to 100 between coupon dates.

3. User Interface Design

There is no click-through product. The user is the evaluation harness. Command: docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine. A volume mount leaves report.html with clean and dirty price, DV01, z-spread, elasticity, and each cash flow.

4. System Architecture & Technical Approach

A regular coupon is face * rate / frequency, discount weight 1. A stub pays face * rate * year fraction. Accrued interest is the elapsed fraction of that coupon. Holidays roll payment dates and leave the accrual grid fixed. Day counts: ACT/365F, ACT/360, ACT/ACT ISDA, ACT/ACT ICMA (quasi-coupon periods), 30/360 US, 30E/360. Yields use safeguarded Newton: bisect if the step leaves the bracket. The curve bootstraps par bonds on a complete coupon grid and rejects a gap. Z-spread is the periodic spread over those discount factors that matches the yield dirty price. Demand is not duration: ln Q = a + b * spread in basis points, and elasticity is (b * 10000) * P / (dP/dy). Bills use P = face / (1 + y t). The hot loop only discounts a prepared schedule.

5. Invariants, Concurrency & Edge Conditions

clean + accrued = dirty, exactly. One extra basis point of yield lowers the dirty price. Yield solved from the clean price matches within 1e-9. On a coupon date, coupon equal to yield implies clean price per 100 equals 100 within 1e-9, including ACT/365F, where a quarter is not 0.25 of a year. Between dates that claim is false on purpose: an 8% annual 30E/360 bond, halfway, has dirty price 108/sqrt(1.08) and clean price 99.923 per 100. Ex-coupon accrued interest is negative, and the dirty gap equals the removed coupon times its discount factor. Float and Decimal cleans on the sample differ by under 1e-13 per 100. Two threads match sequential cleans. Also tested: both 30/360 31st rules, stubs, month-end rolls, negative yields, bills, a rejected curve gap, and z-spread under 1e-8 on a flat 8% par bond. Seed 7 builds 60 unstored bonds.

6. Empirical Benchmarks & Performance Metrics

Environment: Windows 11, CPython 3.12.10, Intel64 Family 6 Model 186, one process. Hot path is PAR-ON-COUPON after the schedule exists, 300 samples, 20 warmup calls. Exact p50 13.8 us, p99 54.6 us, 73,634 discounts/second. Float p50 2.4 us, p99 3.0 us, 321,066/second, 4.36x. A full price, with schedule, curve, and z-spread, is 1,296 bonds/second. The sample command, including the 60-bond proof, finished in 3.2 seconds. Eight demand points recover slope 0.0015 per basis point; the residual is under 1e-30. Assumptions: periodic compounding at the quote frequency, accrual-end discounting, holidays taken from the book.

7. Trade-Off Analysis & Scalability Limits

Decimal discounting costs about 4.4x versus float. That is accepted because a float engine can be made to look right by widening a tolerance. At 10x throughput the discount loop is not the wall: 73,634 exact discounts/second is well above 10 times the 1,296 end-to-end rate. The wall is rebuilding schedules and re-solving z-spread on every bond. Remediation: cache prepared cash flows by term sheet, solve the spread only for price quotes, and vectorize the float loop. Threads match; the GIL means they are not the scale plan.

8. AI Assistance Audit Log (Mandatory)

Cursor Grok 4.7 drafted the code. The tests are the check. One guard was written D(-0.5). In Python -0.5 is a binary float, and this engine rejects floats, so the sample curve raised TypeError before any price. The fix is D("-0.5"). The loader fails if the float form returns. A second claim, that the bond is par whenever the coupon equals the yield, fails the halfway case in section 5. Accrued interest stays the day-count slice. Only the coupon-date case is an invariant.
