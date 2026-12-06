import unittest
from pathlib import Path

import support
from bond_engine.checks import check_bond
from bond_engine.loader import load_book
from bond_engine.pricer import price_bond
from bond_engine.schedule import build_periods


ROOT = Path(__file__).resolve().parents[1]


class SampleBookTests(unittest.TestCase):
    def test_sample_book_prices_and_holds(self):
        book = load_book(ROOT / "data" / "sample")
        self.assertEqual(len(book.bonds), 12)
        self.assertGreater(book.demand.slope_per_bp, 0)
        rolled = None
        for bond in book.bonds:
            priced = price_bond(bond, book.calendar, book.curve, book.demand)
            self.assertIsNone(priced.error)
            failures = check_bond(bond, priced, book.calendar)
            self.assertEqual(failures, [], failures)
            self.assertIsNotNone(priced.z_spread)
            self.assertLess(priced.price_elasticity, 0)
            if bond.id == "PAR-ON-COUPON":
                self.assertLess(abs(priced.clean / bond.face * 100 - 100), support.D("1e-9"))
            if bond.id == "PAR-BETWEEN-COUPONS":
                self.assertGreater(abs(priced.clean / bond.face * 100 - 100), support.D("0.01"))
                self.assertTrue(any("not forced" in item for item in priced.warnings))
            if bond.id == "EX-COUPON":
                self.assertTrue(priced.ex_coupon)
                self.assertLess(priced.accrued, 0)
            if bond.id == "EOM-ROLLED-PAYMENT":
                rolled = (bond, priced)
            if bond.id == "BILL-91":
                self.assertEqual(priced.accrued, 0)
        self.assertIsNotNone(rolled)
        periods = build_periods(rolled[0], book.calendar)
        current = next(item for item in periods if item.accrual_end.isoformat() == "2026-04-30")
        self.assertEqual(current.payment_date.isoformat(), "2026-04-29")
        self.assertNotEqual(current.payment_date, current.accrual_end)


if __name__ == "__main__":
    unittest.main()
