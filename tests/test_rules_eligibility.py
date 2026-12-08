"""Unit tests for the rule book (validation) and the eligibility engine, including exact boundary cases."""
import copy
import unittest
from decimal import Decimal

from loan_assistant.backend import eligibility as EL
from loan_assistant.backend.rulebook import RuleBook
from loan_assistant.errors import RecordNotFound
from loan_assistant.models import Slot
from tests.helpers import MIN_INCOME, RULES, reference_emi, reference_eligible

RB = RuleBook.load()


class Validation(unittest.TestCase):
    def test_amount_boundaries(self):
        self.assertIsNone(RB.validate_slot(Slot.AMOUNT, 50_000))
        self.assertIsNone(RB.validate_slot(Slot.AMOUNT, 2_500_000))
        self.assertEqual(RB.validate_slot(Slot.AMOUNT, 49_999).kind, "too_low")
        self.assertEqual(RB.validate_slot(Slot.AMOUNT, 2_500_001).kind, "too_high")
        self.assertEqual(RB.validate_slot(Slot.AMOUNT, 0).kind, "not_positive")
        self.assertEqual(RB.validate_slot(Slot.AMOUNT, -1).kind, "not_positive")
        self.assertEqual(RB.validate_slot(Slot.AMOUNT, 49_999).rule_id, "R-AMT-01")

    def test_tenure_boundaries(self):
        self.assertIsNone(RB.validate_slot(Slot.TENURE, 12))
        self.assertIsNone(RB.validate_slot(Slot.TENURE, 84))
        self.assertEqual(RB.validate_slot(Slot.TENURE, 11).kind, "too_low")
        self.assertEqual(RB.validate_slot(Slot.TENURE, 85).kind, "too_high")
        self.assertEqual(RB.validate_slot(Slot.TENURE, 85).rule_id, "R-TEN-01")

    def test_income_plausibility_is_validation_but_minimum_income_is_eligibility(self):
        self.assertIsNone(RB.validate_slot(Slot.INCOME, 20_000))  # valid input, will simply be ineligible
        self.assertEqual(RB.validate_slot(Slot.INCOME, 500).kind, "too_low")
        self.assertEqual(RB.validate_slot(Slot.INCOME, 10_000_001).kind, "too_high")

    def test_rate_card_boundaries(self):
        expected = {12: "RC-1", 24: "RC-1", 25: "RC-2", 48: "RC-2", 49: "RC-3", 84: "RC-3"}
        for months, slab in expected.items():
            self.assertEqual(RB.slab_for_tenure(months).slab_id, slab, months)
        for months in (11, 85):
            with self.assertRaises(RecordNotFound):
                RB.slab_for_tenure(months)

    def test_rules_come_from_the_json_file(self):
        self.assertEqual(RB.min_income, MIN_INCOME)
        self.assertEqual(RB.foir_cap, Decimal(RULES["eligibility"]["max_emi_to_income_ratio"]["value"]))


class Evaluate(unittest.TestCase):
    def test_eligible_case_matches_reference(self):
        ev = EL.evaluate(RB, 80_000, 600_000, 48)
        self.assertTrue(ev.eligible)
        self.assertEqual(ev.emi, 15_653)
        self.assertEqual(ev.emi_to_income_pct, "19.6")
        self.assertEqual(ev.max_emi_allowed, 32_000)
        self.assertEqual([c.rule_id for c in ev.checks], ["R-AMT-01", "R-TEN-01", "R-INC-01", "R-FOIR-01"])
        self.assertTrue(all(c.passed for c in ev.checks))
        self.assertIsNone(ev.max_amount_same_tenure)

    def test_emi_limit_boundary_is_inclusive(self):
        """EMI of ₹5,00,000 / 36 months is ₹16,488: income ₹41,220 gives a cap of exactly ₹16,488 (eligible),
        income ₹41,219 gives ₹16,487 (not eligible)."""
        self.assertEqual(reference_emi(500_000, 36), 16_488)
        on_the_line = EL.evaluate(RB, 41_220, 500_000, 36)
        self.assertEqual(on_the_line.max_emi_allowed, 16_488)
        self.assertTrue(on_the_line.eligible)
        just_under = EL.evaluate(RB, 41_219, 500_000, 36)
        self.assertEqual(just_under.max_emi_allowed, 16_487)
        self.assertFalse(just_under.eligible)
        self.assertEqual([c.rule_id for c in just_under.checks if not c.passed], ["R-FOIR-01"])

    def test_minimum_income_boundary_is_inclusive(self):
        self.assertTrue(EL.evaluate(RB, 25_000, 100_000, 36).eligible)
        low = EL.evaluate(RB, 24_999, 100_000, 36)
        self.assertFalse(low.eligible)
        self.assertEqual([c.rule_id for c in low.checks if not c.passed], ["R-INC-01"])

    def test_below_minimum_income_offers_no_alternatives(self):
        ev = EL.evaluate(RB, 20_000, 2_000_000, 36)  # fails R-INC-01 and R-FOIR-01
        self.assertFalse(ev.eligible)
        self.assertIsNone(ev.max_amount_same_tenure)
        self.assertIsNone(ev.min_tenure_same_amount)

    def test_alternatives_are_the_true_optimum(self):
        """Brute-force the optimum with the independent oracle and compare."""
        income, amount, tenure = 80_000, 1_500_000, 48
        cap = int(income * 0.4)
        best_amount = max(p for p in range(50_000, 2_500_001, 1_000) if reference_emi(p, tenure) <= cap)
        best_tenure = next(m for m in range(12, 85) if reference_emi(amount, m) <= cap)
        ev = EL.evaluate(RB, income, amount, tenure)
        self.assertEqual(ev.max_amount_same_tenure, best_amount)
        self.assertEqual(ev.min_tenure_same_amount, best_tenure)
        self.assertEqual((best_amount, best_tenure), (1_226_000, 65))
        # the suggestions really are eligible, and one step beyond is not
        self.assertTrue(reference_eligible(income, best_amount, tenure))
        self.assertFalse(reference_eligible(income, best_amount + 1_000, tenure))
        self.assertFalse(reference_eligible(income, amount, best_tenure - 1))

    def test_verdict_matches_oracle_over_a_grid(self):
        for income in (25_000, 40_000, 60_000, 100_000):
            for amount in (50_000, 300_000, 1_000_000, 2_500_000):
                for tenure in (12, 24, 25, 48, 49, 84):
                    self.assertEqual(EL.evaluate(RB, income, amount, tenure).eligible,
                                     reference_eligible(income, amount, tenure), (income, amount, tenure))

    def test_no_amount_fits_returns_none(self):
        data = copy.deepcopy(RULES)
        data["limits"]["loan_amount"]["min"] = 5_000_000
        data["limits"]["loan_amount"]["max"] = 9_000_000
        rb = RuleBook(data)
        self.assertIsNone(EL.max_amount_for_tenure(rb, 30_000, 84))


if __name__ == "__main__":
    unittest.main()
