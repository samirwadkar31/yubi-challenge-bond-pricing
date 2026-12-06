import unittest
from datetime import date

import support
from bond_engine.busday import HolidayCalendar
from bond_engine.schedule import build_periods


class ScheduleTests(unittest.TestCase):
    def test_backward_grid_and_short_front_stub(self):
        regular = support.bond(dated=date(2024, 1, 15), maturity=date(2027, 1, 15))
        periods = build_periods(regular, HolidayCalendar())
        self.assertEqual([item.accrual_end for item in periods], [
            date(2025, 1, 15), date(2026, 1, 15), date(2027, 1, 15),
        ])
        self.assertTrue(all(item.regular for item in periods))

        stub = support.bond(dated=date(2024, 3, 1), maturity=date(2027, 1, 15))
        periods = build_periods(stub, HolidayCalendar())
        self.assertFalse(periods[0].regular)
        self.assertTrue(all(item.regular for item in periods[1:]))
        self.assertLess(periods[0].units, 1)

    def test_explicit_long_front_stub(self):
        long = support.bond(
            dated=date(2024, 1, 16),
            first_coupon=date(2024, 11, 16),
            maturity=date(2025, 11, 16),
            frequency=2,
            compounding_frequency=2,
            day_count="ACT/ACT ICMA",
        )
        periods = build_periods(long, HolidayCalendar())
        self.assertFalse(periods[0].regular)
        self.assertGreater(periods[0].units, 1)
        self.assertTrue(periods[1].regular)

    def test_modified_following_stays_inside_the_month(self):
        calendar = HolidayCalendar({date(2026, 4, 30)})
        rolled = support.bond(
            dated=date(2025, 4, 30),
            maturity=date(2026, 4, 30),
            settlement=date(2025, 5, 1),
            business_day_convention="modified_following",
        )
        periods = build_periods(rolled, calendar)
        self.assertEqual(periods[0].accrual_end, date(2026, 4, 30))
        self.assertEqual(periods[0].payment_date, date(2026, 4, 29))

        following = support.bond(
            dated=date(2025, 4, 30),
            maturity=date(2026, 4, 30),
            settlement=date(2025, 5, 1),
            business_day_convention="following",
        )
        self.assertEqual(build_periods(following, calendar)[0].payment_date, date(2026, 5, 1))

    def test_ids_are_not_a_pricing_input(self):
        calendar = HolidayCalendar()
        from bond_engine.pricer import price_bond

        left = price_bond(support.bond(id="ONE"), calendar)
        right = price_bond(support.bond(id="TWO", face=support.bond().face), calendar)
        self.assertEqual(left.clean, right.clean)
        self.assertEqual(left.ytm, right.ytm)


if __name__ == "__main__":
    unittest.main()
