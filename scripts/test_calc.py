"""저장소 루트에서 python3 scripts/test_calc.py"""
import io
import json
import tempfile
from contextlib import redirect_stdout
import unittest
from datetime import date
from fractions import Fraction
from pathlib import Path

import calc

CASES = json.loads(Path(__file__).with_name("calc_cases.json").read_text(encoding="utf-8"))


class CalculatorTests(unittest.TestCase):
    def test_cost(self):
        for kind, people, court, paper, electronic in CASES["cost"]:
            rows = calc.filing_cost(20_000_000, kind, people, court)
            self.assertEqual([r[-1] for r in rows], [paper, electronic], kind)
        for args in [(30_000_001, "소액", 2, "지법"), (100, "일반", 2, "시군"), (100, "소액", 1, "지법")]:
            with self.assertRaises(SystemExit):
                calc.filing_cost(*args)

    def test_period(self):
        for start, n, unit, closed, last, prep in CASES["period"]:
            first = date.fromisoformat(start)
            end = calc.deadline(first, f"{n}{unit}")
            self.assertEqual(str(end), last)
            day = calc.weekday_before(end, calc.closed_dates(closed) if closed else ())
            self.assertEqual(str(day) if day > first else None, prep)

    def test_no_preparation_day(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()) as out:
            path = Path(folder) / "prep.ics"
            with self.assertRaisesRegex(SystemExit, "평일이 없습니다"):
                calc.main(["기한", "2026-12-12", "1일", str(path)])
            self.assertNotIn("준비일:", out.getvalue())
            self.assertFalse(path.exists())

    def test_closed_dates(self):
        closed = calc.closed_dates("2027-01-04, 2027-01-01,2027-01-04")
        last = calc.deadline(date(2026, 12, 28), "7일")
        self.assertEqual(last, date(2027, 1, 4))
        prep = calc.weekday_before(last, closed)
        self.assertEqual(prep, date(2026, 12, 31))
        self.assertIn("DTSTART;VALUE=DATE:20261231", calc.calendar_file(prep))
        self.assertEqual(calc.closed_dates("2028-02-29"), {date(2028, 2, 29)})
        for invalid in ("2027-02-29", "2027-01-01,", "20270101", "0000-01-01"):
            with self.assertRaises(SystemExit):
                calc.closed_dates(invalid)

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
