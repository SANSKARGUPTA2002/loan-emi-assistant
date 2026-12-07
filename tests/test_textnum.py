"""Tests for number, money and duration parsing (textnum.py)."""
import unittest
from decimal import Decimal

from loan_assistant.textnum import find_mentions, mark_ranges, words_to_digits


def parse(text):
    return [(m.kind, m.value, m.unit) for m in find_mentions(text)]


class WordsToDigits(unittest.TestCase):
    CASES = {
        "ten lakh": "10 lakh",
        "five years": "5 years",
        "twenty five thousand": "25 thousand",
        "twenty-five thousand": "25 thousand",
        "two hundred fifty thousand": "250 thousand",
        "a lakh": "1 lakh",
        "half a lakh": "0.5 lakh",
        "one and a half lakh": "1.5 lakh",
        "2 and a half years": "2.5 years",
        "one point five lakh": "1.5 lakh",
        "i have two kids": "i have two kids",  # a number word without a unit is left alone
        "tenure of nine": "tenure of nine",
    }

    def test_conversions(self):
        for src, want in self.CASES.items():
            self.assertEqual(words_to_digits(src), want, src)


class Money(unittest.TestCase):
    def test_units_and_formats(self):
        cases = {
            "6 lakh": Decimal(600_000), "6 lakhs": Decimal(600_000), "6 lac": Decimal(600_000), "6 laks": Decimal(600_000),
            "6L": None, "6l": Decimal(600_000), "1.2 crore": Decimal(12_000_000), "1 cr": Decimal(10_000_000),
            "50k": Decimal(50_000), "50 k": Decimal(50_000), "50 thousand": Decimal(50_000), "₹5,00,000": Decimal(500_000),
            "rs. 80000": Decimal(80_000), "rs 80,000": Decimal(80_000), "80000/-": Decimal(80_000), "12 lpa": Decimal(1_200_000),
            "1,23,456": Decimal(123_456), "50,000": Decimal(50_000), "2.5 lakh": Decimal(250_000),
        }
        for text, want in cases.items():
            if want is None:
                continue  # an upper-case L is lower-cased by the NLU before parsing
            mentions = [m for m in find_mentions(text) if m.kind in ("money", "bare")]
            self.assertEqual(len(mentions), 1, text)
            self.assertEqual(mentions[0].value, want, text)

    def test_detached_l_is_not_lakh(self):
        self.assertEqual(parse("5 l"), [("bare", Decimal(5), None)])

    def test_unit_must_end_the_word(self):
        self.assertEqual(parse("5 kids"), [("bare", Decimal(5), None)])

    def test_currency_marks_a_number_as_money(self):
        self.assertEqual(find_mentions("₹800")[0].kind, "money")
        self.assertEqual(find_mentions("800")[0].kind, "bare")
        self.assertFalse(find_mentions("800")[0].money_like)
        self.assertTrue(find_mentions("80000")[0].money_like)

    def test_negative_numbers_keep_their_sign(self):
        m = find_mentions("-5 lakh")[0]
        self.assertTrue(m.negative)
        self.assertEqual(m.raw, "-5 lakh")
        self.assertFalse(find_mentions("5-7 lakh")[1].negative)  # a range dash is not a minus sign


class Durations(unittest.TestCase):
    def test_years_and_months_become_months(self):
        cases = {"4 years": 48, "36 months": 36, "3-year": 36, "5y": 60, "36m": 36, "2 yrs": 24, "18 mo": 18, "1.5 years": 18}
        for text, months in cases.items():
            d = [m for m in find_mentions(text) if m.kind == "duration"]
            self.assertEqual(len(d), 1, text)
            self.assertEqual(d[0].value, Decimal(months), text)

    def test_years_and_months_are_merged(self):
        d = [m for m in find_mentions("2 years 6 months") if m.kind == "duration"]
        self.assertEqual([m.value for m in d], [Decimal(30)])
        d = [m for m in find_mentions("2 years and 6 months") if m.kind == "duration"]
        self.assertEqual([m.value for m in d], [Decimal(30)])

    def test_per_month_is_not_a_duration(self):
        self.assertFalse([m for m in find_mentions("80000 per month") if m.kind == "duration"])


class OtherMentions(unittest.TestCase):
    def test_application_id_is_not_read_as_money(self):
        kinds = [m.kind for m in find_mentions("status of ln-100004")]
        self.assertEqual(kinds, ["app_id"])

    def test_percent(self):
        self.assertEqual(find_mentions("9%")[0].kind, "percent")


class Ranges(unittest.TestCase):
    def flagged(self, text):
        ms = find_mentions(text)
        return len(mark_ranges(text, ms))

    def test_range_forms(self):
        for text in ["5-7 lakh", "5 to 7 lakh", "between 5 and 7 lakh", "50k or 60k", "3 to 5 years", "5 lakh to 7 lakh"]:
            self.assertEqual(self.flagged(text), 1, text)

    def test_two_separate_facts_are_not_a_range(self):
        for text in ["i earn 50k and need 5 lakh", "6 lakh for 4 years", "50k and 5 lakh"]:
            self.assertEqual(self.flagged(text), 0, text)


if __name__ == "__main__":
    unittest.main()
