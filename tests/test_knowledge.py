"""Tests for policy retrieval (backend/knowledge.py): correct passage, honest misses, no drift from rules.json."""
import re
import unittest

from loan_assistant.backend.knowledge import PolicyKnowledgeBase, stem, tokenize
from loan_assistant.backend.rulebook import RuleBook
from tests.helpers import RULES

RB = RuleBook.load()
KB = PolicyKnowledgeBase.load(RB)

QUERIES = [
    ("what is the minimum income needed", "R-INC-01"),
    ("what's the interest rate", "R-RATE-01"),
    ("how is EMI calculated", "M-EMI-01"),
    ("what's the maximum loan amount", "R-AMT-01"),
    ("what is the longest tenure", "R-TEN-01"),
    ("how do I apply", "M-APPLY-01"),
    ("what is the EMI limit", "R-FOIR-01"),
    ("what is foir", "R-FOIR-01"),
    ("tell me the eligibility rules", "M-ELIG-01"),
    ("what documents do I need", "M-SCOPE-01"),
    ("what is my credit score", "M-SCOPE-01"),
    ("how much interest will i pay", "R-RATE-01"),
]
MISSES = ["what's the weather today", "tell me a joke", "who won the cricket match", "recommend a restaurant"]


class Retrieval(unittest.TestCase):
    def test_top_passage_is_the_expected_one(self):
        for query, expected in QUERIES:
            hits = KB.search(query)
            self.assertTrue(hits, query)
            self.assertEqual(hits[0]["id"], expected, f"{query!r} -> {[h['id'] for h in hits]}")

    def test_unrelated_questions_return_nothing_rather_than_a_guess(self):
        for query in MISSES:
            self.assertEqual(KB.search(query), [], query)

    def test_results_are_sorted_and_limited(self):
        hits = KB.search("interest rate and emi", top_k=2)
        self.assertLessEqual(len(hits), 2)
        self.assertEqual([h["score"] for h in hits], sorted((h["score"] for h in hits), reverse=True))

    def test_search_is_deterministic(self):
        self.assertEqual(KB.search("minimum income"), KB.search("minimum income"))


class NoDriftFromRules(unittest.TestCase):
    def test_all_placeholders_are_filled(self):
        for p in KB.passages:
            self.assertIsNone(re.search(r"[{}]", p["text"]), p["id"])

    def test_passage_numbers_equal_the_rule_values(self):
        text = {p["id"]: p["text"] for p in KB.passages}
        self.assertIn("₹50,000", text["R-AMT-01"])
        self.assertIn("₹25,00,000", text["R-AMT-01"])
        self.assertIn("12 and 84 months", text["R-TEN-01"])
        self.assertIn("₹25,000", text["R-INC-01"])
        self.assertIn("40%", text["R-FOIR-01"])
        for slab in RULES["rate_card"]["slabs"]:
            self.assertIn(f"{slab['annual_rate_pct']}% p.a. ({slab['slab_id']})", text["R-RATE-01"])


class Helpers(unittest.TestCase):
    def test_tokenize_drops_stopwords_and_expands_synonyms(self):
        self.assertEqual(tokenize("what is the ROI"), ["roi", "interest", "rate"])

    def test_stem_strips_plural_and_truncates(self):
        self.assertEqual(stem("rates"), "rate")
        self.assertEqual(stem("calculated"), stem("calculation"))


if __name__ == "__main__":
    unittest.main()
