"""저장소 루트에서 python3 scripts/test_calc.py"""
import unittest
from datetime import date
from fractions import Fraction

import calc


class CalculatorTests(unittest.TestCase):
    def test_whole_won_at_decimal_boundary(self):
        dates = date(2026, 1, 1), date(2026, 3, 14)
        for rate in (4.1, Fraction("4.1")):
            days, amount = calc.interest(1_000_000, *dates, rate)
            self.assertEqual((days, amount), (73, 8200))
            self.assertEqual(calc.ledger(1_000_000, *dates, rate)[1], amount)

    def test_inclusive_day_and_invalid_arguments(self):
        day = date(2026, 2, 1)
        self.assertEqual(calc.interest(100, day, day, 0), (1, 0))
        with self.assertRaises(SystemExit):
            calc.interest(100, day, date(2026, 1, 31), 5)
        with self.assertRaises(SystemExit):
            calc.interest(100, day, day, -1)
        for amount in (-1, 0):
            with self.assertRaises(SystemExit):
                calc.stamps(amount)
            with self.assertRaises(SystemExit):
                calc.interest(amount, day, day, 1)

    def test_existing_samples(self):
        calc.demo()


if __name__ == "__main__":
    unittest.main()
