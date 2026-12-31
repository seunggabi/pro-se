"""저장소 루트에서 python3 scripts/test_calc.py"""
import json
import unittest
from datetime import date
from fractions import Fraction
from pathlib import Path

import calc

CASES = json.loads(Path(__file__).with_name("calc_cases.json").read_text(encoding="utf-8"))


class CalculatorTests(unittest.TestCase):
    def test_interest_cases(self):
        for case in CASES["interest"]:
            dates = date.fromisoformat(case["start"]), date.fromisoformat(case["end"])
            for rate in (float(case["rate"]), Fraction(case["rate"])):
                with self.subTest(case=case, rate=rate):
                    args = case["principal"], *dates, rate
                    self.assertEqual(calc.interest(*args), (case["days"], case["won"]))
                    self.assertEqual(calc.ledger(*args)[1], case["won"])

    def test_stamp_cases(self):
        for case in CASES["stamps"]:
            with self.subTest(amount=case["amount"]):
                expected = {key: tuple(pair) for key, pair in case["expected"].items()}
                self.assertEqual(calc.stamps(case["amount"]), expected)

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
