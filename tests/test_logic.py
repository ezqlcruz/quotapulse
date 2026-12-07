"""
Unit tests for the business rules and validation.

Run with:  python -m unittest discover tests
"""

import unittest
from datetime import date
from unittest import mock

import csv_tools
import holidays_api
import logic
import validators


class SellingDayTests(unittest.TestCase):
    def test_december_2026_has_22_selling_days_with_christmas_removed(self):
        days = logic.selling_days(2026, 12, {"2026-12-25"})
        self.assertEqual(len(days), 22)
        self.assertNotIn(date(2026, 12, 25), days)

    def test_weekends_are_never_selling_days(self):
        days = logic.selling_days(2026, 12, set())
        self.assertTrue(all(d.weekday() < 5 for d in days))

    def test_today_counts_only_after_sales_are_logged(self):
        days = logic.selling_days(2026, 12, set())
        today = date(2026, 12, 3)                       # a Thursday
        self.assertEqual(logic.elapsed_selling_days(days, today, sold_today=False), 2)
        self.assertEqual(logic.elapsed_selling_days(days, today, sold_today=True), 3)


class ForecastTests(unittest.TestCase):
    def test_run_rate_forecast(self):
        # $10,000 in 4 of 20 selling days -> $2,500 a day -> $50,000
        self.assertEqual(logic.forecast(10_000, 4, 20), 50_000)

    def test_no_days_used_returns_sales_so_far(self):
        self.assertEqual(logic.forecast(0, 0, 20), 0)

    def test_finished_month_forecast_is_actual(self):
        self.assertEqual(logic.forecast(48_000, 20, 20), 48_000)

    def test_pace_status_thresholds(self):
        self.assertEqual(logic.pace_status(1.0), logic.ON_TRACK)
        self.assertEqual(logic.pace_status(0.95), logic.WATCH)
        self.assertEqual(logic.pace_status(0.89), logic.BEHIND)


class CommissionTests(unittest.TestCase):
    def test_below_quota_pays_base_rate_only(self):
        self.assertEqual(logic.commission(40_000, 50_000, 0.05, 0.08), 2_000)

    def test_above_quota_pays_higher_rate_on_the_extra(self):
        # 50,000 x 5% + 10,000 x 8% = 2,500 + 800
        self.assertEqual(logic.commission(60_000, 50_000, 0.05, 0.08), 3_300)


class ScorecardTests(unittest.TestCase):
    def test_needed_per_day(self):
        reps = [{"id": 1, "name": "A", "territory": "T", "monthly_quota": 20_000}]
        sales = [{"rep_id": 1, "amount": 5_000.0}]
        card = logic.rep_scorecards(reps, sales, elapsed=5, total=20)[0]
        self.assertEqual(card["forecast"], 20_000)
        self.assertEqual(card["needed_per_day"], 1_000)       # 15,000 left over 15 days
        self.assertEqual(card["status"], logic.ON_TRACK)


class AtRiskTests(unittest.TestCase):
    def _history(self, dates, customer_id=1):
        return [{"customer_id": customer_id, "customer": "Test Grill", "city": "Auburn", "rep_id": 1,
                 "rep_name": "Rep", "sale_date": d, "amount": 1000.0} for d in dates]

    def test_customer_quiet_past_their_usual_gap_is_flagged(self):
        history = self._history(["2026-10-01", "2026-10-08", "2026-10-15", "2026-10-22"])
        flagged = logic.at_risk_accounts(history, date(2026, 11, 10), multiplier=1.5)
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]["usual_gap"], 7)
        self.assertEqual(flagged[0]["days_quiet"], 19)

    def test_customer_ordering_on_schedule_is_not_flagged(self):
        history = self._history(["2026-10-01", "2026-10-08", "2026-10-15", "2026-10-22"])
        self.assertEqual(logic.at_risk_accounts(history, date(2026, 10, 28), multiplier=1.5), [])

    def test_needs_at_least_three_orders(self):
        history = self._history(["2026-10-01", "2026-10-08"])
        self.assertEqual(logic.at_risk_accounts(history, date(2026, 12, 1)), [])


class ValidatorTests(unittest.TestCase):
    good = {"sale_date": "2026-12-04", "rep_id": "1", "customer": "Iron Skillet Diner",
            "product": "Fryer oil", "category": "Food & Beverage", "amount": "$1,250.50"}

    def test_good_sale_passes_and_amount_is_cleaned(self):
        clean, errors = validators.validate_sale(self.good, {1}, today=date(2026, 12, 6))
        self.assertEqual(errors, {})
        self.assertEqual(clean["amount"], 1250.50)

    def test_bad_values_get_messages(self):
        bad = dict(self.good, sale_date="2026-12-20", rep_id="9", category="Nope", amount="-4", customer="<b>")
        _clean, errors = validators.validate_sale(bad, {1}, today=date(2026, 12, 6))
        self.assertEqual(set(errors), {"sale_date", "rep_id", "category", "amount", "customer"})

    def test_month_parser_falls_back_on_bad_input(self):
        self.assertEqual(validators.parse_month("2026-13", today=date(2026, 12, 6)), (2026, 12))
        self.assertEqual(validators.parse_month("2026-11", today=date(2026, 12, 6)), (2026, 11))

    def test_safe_next_blocks_other_sites(self):
        self.assertEqual(validators.safe_next("//evil.example"), "/")
        self.assertEqual(validators.safe_next("/sales"), "/sales")


class CsvSafetyTests(unittest.TestCase):
    def test_formula_cells_are_neutralised(self):
        self.assertEqual(csv_tools._safe("=HYPERLINK(\"x\")"), "'=HYPERLINK(\"x\")")
        self.assertEqual(csv_tools._safe("Iron Skillet"), "Iron Skillet")


class HolidayApiTests(unittest.TestCase):
    def test_keeps_only_nationwide_holidays(self):
        fake = mock.Mock()
        fake.json.return_value = [
            {"date": "2026-12-25", "name": "Christmas Day", "global": True, "counties": None, "types": ["Public"]},
            {"date": "2026-04-27", "name": "State holiday", "global": False, "counties": ["US-AL"], "types": ["Public"]},
        ]
        fake.raise_for_status.return_value = None
        with mock.patch("holidays_api.requests.get", return_value=fake):
            holidays = holidays_api.fetch_from_api(2026, "US")
        self.assertEqual(holidays, [{"date": "2026-12-25", "name": "Christmas Day"}])


if __name__ == "__main__":
    unittest.main()
