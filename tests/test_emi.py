"""Unit tests for the EMI mathematics (back-end/emi.py): known references, an independent oracle, invariants."""
import unittest
from decimal import Decimal

from loan_assistant.backend import emi as E
from tests.helpers import SLABS, reference_emi, reference_emi_exact, reference_rate


class KnownReferenceValues(unittest.TestCase):
    """Widely quoted textbook figures (not produced by this code base)."""

    def test_ten_lakh_ten_percent_ten_years(self):
        self.assertEqual(E.emi(1_000_000, "10", 120), 13215)

    def test_five_lakh_twelve_percent_five_years(self):
        self.assertEqual(E.emi(500_000, "12", 60), 11122)

    def test_zero_rate_is_straight_line(self):
        self.assertEqual(E.emi(120_000, "0", 12), 10_000)

    def test_rounding_is_half_up(self):
        self.assertEqual(E.emi(100_001, "0", 2), 50_001)  # 50,000.5 -> 50,001


class AgainstIndependentOracle(unittest.TestCase):
    def test_every_amount_and_tenure_matches_float_formula(self):
        worst = 0.0
        for principal in range(50_000, 2_500_001, 50_000):
            for months in range(12, 85):
                exact = reference_emi_exact(principal, months)
                got = E.emi(principal, str(reference_rate(months)), months)
                worst = max(worst, abs(got - exact))
                self.assertEqual(got, reference_emi(principal, months), (principal, months))
        self.assertLessEqual(worst, 0.5)

    def test_loan_amortises_to_zero(self):
        """Paying the exact EMI every month must clear the loan: validates the formula, not just the arithmetic."""
        for principal, rate, months in [(1_000_000, "10", 120), (600_000, "11.50", 48), (1_500_000, "12.50", 72)]:
            r = Decimal(rate) / 1200
            payment = E.emi_exact(principal, rate, months)
            balance = Decimal(principal)
            for _ in range(months):
                balance = balance * (1 + r) - payment
            self.assertLess(abs(balance), Decimal("0.000001"), (principal, rate, months))


class Inverse(unittest.TestCase):
    def test_max_principal_is_the_inverse_of_emi(self):
        for _lo, hi, rate in SLABS:
            for cap in (10_000, 20_000, 32_000):
                p = E.max_principal(cap, str(rate), hi)
                self.assertAlmostEqual(float(E.emi_exact(int(p), str(rate), hi)), cap, delta=0.01 * cap)
                self.assertLessEqual(E.emi_exact(int(p), str(rate), hi), cap)

    def test_totals(self):
        self.assertEqual(E.totals(15_653, 600_000, 48), (751_344, 151_344))

    def test_floor_to(self):
        self.assertEqual(E.floor_to(Decimal("1226999.99"), 1000), 1_226_000)


class Validation(unittest.TestCase):
    def test_non_positive_inputs_raise(self):
        with self.assertRaises(ValueError):
            E.emi(0, "10", 12)
        with self.assertRaises(ValueError):
            E.emi(1000, "10", 0)


if __name__ == "__main__":
    unittest.main()
