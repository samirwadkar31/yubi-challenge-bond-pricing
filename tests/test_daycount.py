import unittest
from datetime import date
from decimal import Decimal

import support
from bond_engine.dates import add_months
from bond_engine.daycount import year_fraction
from bond_engine.numeric import D


class DayCountTests(unittest.TestCase):
    def test_thirty_e_and_us_diverge_on_a_31st(self):
        start, end = date(2024, 1, 15), date(2024, 1, 31)
        self.assertEqual(year_fraction("30E/360", start, end), D(15) / D(360))
        self.assertEqual(year_fraction("30/360 US", start, end), D(16) / D(360))

    def test_thirty_us_maps_both_31sts(self):
        start, end = date(2024, 1, 31), date(2024, 3, 31)
        self.assertEqual(year_fraction("30/360 US", start, end), D(60) / D(360))
        self.assertEqual(year_fraction("30E/360", start, end), D(60) / D(360))

    def test_actual_365_leap_span(self):
        self.assertEqual(
            year_fraction("ACT/365F", date(2024, 1, 1), date(2025, 1, 1)),
            D(366) / D(365),
        )

    def test_act_act_isda_splits_on_new_year(self):
        start, end = date(2023, 7, 1), date(2024, 7, 1)
        self.assertEqual((date(2024, 1, 1) - start).days, 184)
        self.assertEqual((end - date(2024, 1, 1)).days, 182)
        expected = D(184) / D(365) + D(182) / D(366)
        self.assertEqual(year_fraction("ACT/ACT ISDA", start, end), expected)

    def test_act_act_isda_whole_leap_year_is_one(self):
        self.assertEqual(
            year_fraction("ACT/ACT ISDA", date(2024, 1, 1), date(2025, 1, 1)),
            Decimal(1),
        )

    def test_icma_regular_period_is_one_over_frequency(self):
        start, end = date(2024, 4, 16), date(2024, 10, 16)
        fraction = year_fraction(
            "ACT/ACT ICMA", start, end, frequency=2, anchor=end, end_of_month=False
        )
        self.assertEqual(fraction, D(1) / D(2))

    def test_icma_long_stub_splits_quasi_periods(self):
        start, end = date(2024, 1, 15), date(2024, 9, 15)
        quasi_a = (date(2024, 3, 15) - date(2023, 9, 15)).days
        piece_a = (date(2024, 3, 15) - start).days
        quasi_b = (end - date(2024, 3, 15)).days
        expected = D(piece_a) / (D(2) * D(quasi_a)) + D(quasi_b) / (D(2) * D(quasi_b))
        got = year_fraction("ACT/ACT ICMA", start, end, frequency=2, anchor=end)
        self.assertEqual(got, expected)

    def test_end_of_month_does_not_stick_to_february(self):
        self.assertEqual(add_months(date(2024, 1, 31), 1, True), date(2024, 2, 29))
        self.assertEqual(add_months(date(2024, 2, 29), 1, True), date(2024, 3, 31))

    def test_binary_float_is_rejected(self):
        with self.assertRaises(TypeError):
            D(0.08)


if __name__ == "__main__":
    unittest.main()
