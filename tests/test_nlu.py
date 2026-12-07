"""NLU tests: the labelled utterance set plus targeted behaviours the dialogue manager depends on."""
import unittest

from loan_assistant.evaluation import evaluate_case, load_nlu_cases, score_nlu
from loan_assistant.models import Awaiting, Intent, Slot, Stage
from loan_assistant.nlu import NLUContext, RuleBasedNLU

NLU = RuleBasedNLU()
CASES = load_nlu_cases()


class LabelledSet(unittest.TestCase):
    def test_every_supported_utterance_is_understood_exactly(self):
        failures = []
        for case in CASES:
            if case.get("known_limitation"):
                continue
            r = evaluate_case(case, NLU)
            if not r["passed"]:
                failures.append((case["id"], case["text"], r["fn"], r["fp"], r["predicted_acts"], r["predicted_flags"]))
        self.assertEqual(failures, [])

    def test_known_limitations_fail_safe(self):
        """A miss may ask the user or leave a slot empty, but it must never produce a wrong value."""
        limitations = [c for c in CASES if c.get("known_limitation")]
        self.assertGreaterEqual(len(limitations), 3)
        for case in limitations:
            r = evaluate_case(case, NLU)
            self.assertFalse(r["passed"], f"{case['id']} is marked as a limitation but passes - unmark it")
            self.assertEqual(r["fp"], [], f"{case['id']} {case['text']!r}: silently wrong value {r['predicted_entities']}")

    def test_aggregate_scores(self):
        m = score_nlu(CASES)
        self.assertGreaterEqual(len(CASES), 100)
        self.assertEqual(m["micro"]["precision"], 1.0)
        self.assertGreaterEqual(m["micro"]["recall"], 0.97)
        # the only wrong dialogue acts are on utterances that are documented as known limitations
        act_misses = [r for r in (evaluate_case(c, NLU) for c in CASES) if not r["acts_ok"]]
        self.assertTrue(all(r["known_limitation"] for r in act_misses), [r["id"] for r in act_misses])
        self.assertGreaterEqual(m["act_exact_match"], 0.99)
        self.assertEqual(m["flag_accuracy"], 1.0)
        self.assertEqual(m["case_pass_rate_excluding_known_limitations"], 1.0)


def parse(text, stage="NEW", awaiting=None, slot=None, slots=None, has_quote=False, data=None):
    aw = Awaiting(awaiting, Slot(slot) if slot else None, data or {}) if awaiting else None
    return NLU.parse(text, NLUContext(Stage(stage), aw, slots or {}, has_quote))


def ents(result):
    return [(e.slot.value, e.value) for e in result.entities]


class RoleAssignment(unittest.TestCase):
    def test_nearest_cue_decides_when_both_appear(self):
        r = parse("I want 6 lakh but my salary is 90000 per month")
        self.assertIn(("loan_amount", 600000), ents(r))
        self.assertIn(("monthly_income", 90000), ents(r))

    def test_same_number_changes_role_with_its_question(self):
        asked_income = parse("60000", "COLLECTING", "slot", "monthly_income")
        asked_amount = parse("60000", "COLLECTING", "slot", "loan_amount")
        self.assertEqual(ents(asked_income), [("monthly_income", 60000)])
        self.assertEqual(ents(asked_amount), [("loan_amount", 60000)])

    def test_explicit_cue_beats_the_pending_question(self):
        r = parse("I need 6 lakh", "COLLECTING", "slot", "monthly_income")
        self.assertEqual(ents(r), [("loan_amount", 600000)])

    def test_durations_are_always_tenure(self):
        self.assertEqual(ents(parse("for 4 years", "COLLECTING", "slot", "loan_amount")), [("tenure_months", 48)])

    def test_annual_income_is_converted_to_monthly(self):
        r = parse("I earn 12 lakh per annum")
        self.assertEqual(ents(r), [("monthly_income", 100000)])
        self.assertEqual(r.entities[0].period, "annual")

    def test_income_without_period_is_flagged_not_guessed(self):
        r = parse("my salary is 60000")
        self.assertTrue(r.entities[0].needs_period)
        self.assertFalse(r.entities[0].assumed_by_question)

    def test_income_answer_to_the_monthly_question_is_marked_as_assumed(self):
        r = parse("60000", "COLLECTING", "slot", "monthly_income")
        self.assertTrue(r.entities[0].needs_period and r.entities[0].assumed_by_question)

    def test_period_answer_when_awaiting_period(self):
        for text, period in [("monthly", "monthly"), ("per month", "monthly"), ("yearly", "annual"), ("per annum", "annual")]:
            r = parse(text, "COLLECTING", "income_period", data={"value": 60000})
            self.assertEqual(r.flags.get("period_answer"), period, text)


class Corrections(unittest.TestCase):
    Q = dict(stage="QUOTED", has_quote=True, slots={"monthly_income": 80000, "loan_amount": 600000, "tenure_months": 48})

    def test_money_without_cue_after_a_quote_means_loan_amount(self):
        self.assertEqual(ents(parse("make it 8 lakh", **self.Q)), [("loan_amount", 800000)])

    def test_relative_changes(self):
        r = parse("increase the loan by 2 lakh", **self.Q)
        self.assertEqual((r.entities[0].slot, r.entities[0].value, r.entities[0].relative), (Slot.AMOUNT, 200000, "add"))
        r = parse("reduce the tenure by 6 months", **self.Q)
        self.assertEqual((r.entities[0].slot, r.entities[0].value, r.entities[0].relative), (Slot.TENURE, 6, "sub"))

    def test_absolute_change_is_not_relative(self):
        self.assertIsNone(parse("reduce the tenure to 24 months", **self.Q).entities[0].relative)

    def test_repair_inside_one_message_keeps_the_last_value(self):
        self.assertEqual(ents(parse("I need 5 lakh, no wait, 6 lakh")), [("loan_amount", 600000)])

    def test_contradiction_without_repair_cue_is_flagged(self):
        r = parse("I need 5 lakh or maybe 6 lakh loan")
        self.assertEqual(r.entities, [])
        self.assertIn("conflicting_values", r.flags)

    def test_bare_small_number_is_ambiguous_after_a_quote(self):
        r = parse("make it 5", **self.Q)
        self.assertEqual(r.entities, [])
        self.assertEqual(r.flags["ambiguous_numbers"], ["5"])


class TenureUnits(unittest.TestCase):
    def test_unitless_tenure_keeps_both_candidates(self):
        e = parse("5", "COLLECTING", "slot", "tenure_months").entities[0]
        self.assertEqual((e.value, e.candidates), (None, [60, 5]))

    def test_fractional_months_are_rejected(self):
        r = parse("1.7 years", "COLLECTING", "slot", "tenure_months")
        self.assertEqual(r.entities, [])
        self.assertEqual(r.flags["fractional_tenure"], "1.7 years")


class Intents(unittest.TestCase):
    def acts(self, text, **kw):
        return {a for a in parse(text, **kw).acts}

    def test_yes_no_only_without_slot_values(self):
        conf = dict(stage="CONFIRMING", awaiting="confirm_submit", has_quote=True)
        self.assertEqual(self.acts("yes", **conf), {Intent.CONFIRM})
        self.assertEqual(self.acts("yes please", **conf), {Intent.CONFIRM})
        self.assertNotIn(Intent.CONFIRM, self.acts("yes, make it 7 lakh", **conf))
        self.assertNotIn(Intent.DENY, self.acts("no, make it 7 lakh", **conf))
        self.assertEqual(self.acts("no thanks", **conf) & {Intent.DENY}, {Intent.DENY})

    def test_how_to_apply_is_a_question_not_a_submission(self):
        self.assertEqual(self.acts("how do I apply?"), {Intent.ASK_POLICY})
        self.assertIn(Intent.SUBMIT, self.acts("apply now"))

    def test_application_id_triggers_status_lookup(self):
        r = parse("LN-100001")
        self.assertIn(Intent.CHECK_STATUS, r.acts)
        self.assertEqual(r.flags["application_id"], "LN-100001")

    def test_personal_loan_is_supported_but_other_products_are_not(self):
        self.assertNotIn(Intent.UNSUPPORTED_PRODUCT, self.acts("I want a personal loan"))
        for text in ["home loan please", "car loan of 5 lakh", "I need a gold loan", "education loan", "a mortgage"]:
            self.assertIn(Intent.UNSUPPORTED_PRODUCT, self.acts(text), text)

    def test_empty_and_gibberish(self):
        self.assertEqual(self.acts("zzz ???"), {Intent.UNKNOWN})


if __name__ == "__main__":
    unittest.main()
