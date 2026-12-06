import unittest
from datetime import date

import support
from bond_engine.busday import HolidayCalendar
from bond_engine.curve import bootstrap_par
from bond_engine.dates import add_months
from bond_engine.elasticity import fit_demand, price_elasticity
from bond_engine.errors import MarketDataError
from bond_engine.numeric import D
from bond_engine.pricer import price_bond


class CurveAndDemandTests(unittest.TestCase):
    def test_flat_par_curve_reproduces_a_par_bond(self):
        as_of = date(2026, 4, 16)
        pillars = []
        for year in range(1, 8):
            pillars.append((add_months(as_of, 12 * year, False), D("0.08")))
        curve = bootstrap_par(as_of, "30E/360", 1, pillars)
        term = support.bond(
            dated=date(2022, 4, 16),
            maturity=date(2031, 4, 16),
            settlement=as_of,
            coupon_rate=D("0.08"),
            quote_value=D("0.08"),
            face=D(100),
        )
        priced = price_bond(term, HolidayCalendar(), curve)
        self.assertLess(abs(priced.dirty - D(100)), D("1e-9"))
        self.assertLess(abs(priced.z_spread), D("1e-8"))
        self.assertLess(abs(priced.curve_dirty - priced.dirty), D("1e-8"))

    def test_par_bootstrap_rejects_a_gap(self):
        as_of = date(2026, 4, 16)
        pillars = [
            (date(2027, 4, 16), D("0.07")),
            (date(2029, 4, 16), D("0.08")),
        ]
        with self.assertRaises(MarketDataError):
            bootstrap_par(as_of, "30E/360", 1, pillars)

    def test_price_elasticity_is_negative_when_demand_rises_with_spread(self):
        observations = [(D(spread), (D(10) + D("0.002") * D(spread)).exp()) for spread in (0, 25, 50, 80)]
        fit = fit_demand(observations)
        term = support.bond(quote_value=D("0.09"), settlement=date(2024, 3, 15))
        priced = price_bond(term, HolidayCalendar(), demand=fit)
        self.assertGreater(fit.slope_per_bp, 0)
        self.assertLess(priced.price_elasticity, 0)
        self.assertLess(abs(priced.price_elasticity - price_elasticity(fit, priced.dirty, -priced.dv01 / D("0.0001"))), D("1e-9"))


if __name__ == "__main__":
    unittest.main()
