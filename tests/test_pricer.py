import unittest
from datetime import date
from decimal import Decimal

import support
from bond_engine.busday import HolidayCalendar
from bond_engine.checks import check_bond, elasticity_recovery, par_conditions
from bond_engine.numeric import D
from bond_engine.pricer import price_bond
from bond_engine.synthetic import stress_bonds


class PricerTests(unittest.TestCase):
    def setUp(self):
        self.calendar = HolidayCalendar()

    def test_par_on_coupon_date_is_exact(self):
        priced = price_bond(support.bond(), self.calendar)
        self.assertTrue(par_conditions(support.bond(), priced))
        self.assertLess(abs(priced.clean - D(100)), D("1e-9"))
        self.assertEqual(priced.accrued, 0)
        self.assertEqual(priced.clean + priced.accrued, priced.dirty)

    def test_actual_365_regular_bond_is_still_par_on_a_coupon_date(self):
        """A quarter is not 0.25 of an ACT/365 year. The coupon is contractual anyway."""
        term = support.bond(
            day_count="ACT/365F",
            frequency=4,
            compounding_frequency=4,
            dated=date(2024, 1, 15),
            maturity=date(2026, 1, 15),
            settlement=date(2025, 1, 15),
            coupon_rate=D("0.06"),
            quote_value=D("0.06"),
        )
        priced = price_bond(term, self.calendar)
        self.assertTrue(par_conditions(term, priced))
        self.assertLess(abs(priced.clean / term.face * 100 - 100), D("1e-9"))

    def test_between_coupons_par_is_not_forced(self):
        term = support.bond(settlement=date(2024, 7, 15), maturity=date(2025, 1, 15))
        priced = price_bond(term, self.calendar)
        expected_dirty = D(108) / D("1.08").sqrt()
        self.assertLess(abs(priced.dirty - expected_dirty), D("1e-12"))
        self.assertEqual(priced.accrued, D(4))
        self.assertEqual(priced.clean, priced.dirty - priced.accrued)
        self.assertGreater(abs(priced.clean - 100), D("0.01"))

    def test_zero_yield_is_the_sum_of_cash_flows(self):
        term = support.bond(quote_value=D(0), maturity=date(2025, 1, 15))
        priced = price_bond(term, self.calendar)
        self.assertEqual(priced.dirty, D(108))

    def test_negative_yield_discount(self):
        term = support.bond(
            coupon_rate=D("0.02"),
            quote_value=D("-0.0025"),
            maturity=date(2025, 1, 15),
            face=D(100),
        )
        priced = price_bond(term, self.calendar)
        self.assertLess(abs(priced.dirty - D(102) / D("0.9975")), D("1e-12"))

    def test_round_trip_monotonicity_and_dv01_bump(self):
        term = support.bond(settlement=date(2024, 4, 15), quote_value=D("0.091"))
        priced = price_bond(term, self.calendar)
        self.assertEqual(check_bond(term, priced, self.calendar), [])
        down = price_bond(
            support.bond(settlement=date(2024, 4, 15), quote_value=D("0.091") - D("0.0001")),
            self.calendar,
        )
        up = price_bond(
            support.bond(settlement=date(2024, 4, 15), quote_value=D("0.091") + D("0.0001")),
            self.calendar,
        )
        central = (down.dirty - up.dirty) / 2
        self.assertLess(abs(priced.dv01 - central), D("1e-6"))
        growth = D(1) + priced.ytm / D(term.compounding_frequency)
        self.assertLess(abs(priced.modified_duration - priced.macaulay_years / growth), D("1e-12"))

    def test_ex_coupon_removes_the_discounted_coupon(self):
        common = dict(
            dated=date(2024, 4, 20),
            maturity=date(2027, 4, 20),
            settlement=date(2026, 4, 16),
            coupon_rate=D("0.075"),
            quote_value=D("0.08"),
        )
        cum = price_bond(support.bond(**common, ex_coupon_days=0), self.calendar)
        ex = price_bond(support.bond(**common, ex_coupon_days=5), self.calendar)
        self.assertTrue(ex.ex_coupon)
        self.assertLess(ex.accrued, 0)
        coupon = support.bond(**common).face * D("0.075")
        removed = next(flow for flow in cum.cashflows if flow.accrual_end == date(2026, 4, 20))
        factor = cum.discount_factors[cum.cashflows.index(removed)]
        self.assertLess(abs((cum.dirty - ex.dirty) - coupon * factor), D("1e-9"))

    def test_bill_simple_yield_and_discount_rate(self):
        tenor = D(91) / D(365)
        bill = support.bond(
            instrument="bill",
            day_count="ACT/365F",
            dated=date(2026, 4, 16),
            settlement=date(2026, 4, 16),
            maturity=date(2026, 7, 16),
            coupon_rate=D(0),
            quote_value=D("0.065"),
            face=D(100),
        )
        priced = price_bond(bill, self.calendar)
        expected = D(100) / (D(1) + D("0.065") * tenor)
        self.assertLess(abs(priced.dirty - expected), D("1e-12"))
        self.assertEqual(priced.accrued, 0)
        rate_bill = support.bond(
            instrument="bill",
            day_count="ACT/365F",
            dated=date(2026, 4, 16),
            settlement=date(2026, 4, 16),
            maturity=date(2026, 7, 16),
            coupon_rate=D(0),
            quote_type="discount_rate",
            quote_value=D("0.06"),
            face=D(100),
        )
        quoted = price_bond(rate_bill, self.calendar)
        self.assertLess(abs(quoted.dirty - D(100) * (D(1) - D("0.06") * tenor)), D("1e-12"))
        self.assertEqual(check_bond(bill, priced, self.calendar), [])

    def test_seeded_book_holds_invariants(self):
        for term in stress_bonds(25, seed=19):
            priced = price_bond(term, self.calendar)
            failures = check_bond(term, priced, self.calendar)
            self.assertEqual(failures, [], failures)

    def test_elasticity_slope_is_recovered_and_signed(self):
        self.assertEqual(elasticity_recovery(23), [])


if __name__ == "__main__":
    unittest.main()
