"""Regression tests for the defects found by an independent AI QA review (DEF-11 ... DEF-25 in the report).

The tester was a separate AI agent briefed as a QA engineer: it drove the assistant through its Python interface the way
many different users would (about 630 conversations), computed its own expected EMIs and reported what looked wrong. Each
of its 15 findings was reproduced, fixed and pinned here, so a later change cannot silently bring it back. One test class
per defect; the class docstring says what used to happen. The report discloses that this review was performed by an AI
agent, not by human testers; the group must re-run these tests and say what it verified itself.
"""
import json
import re
import unittest

from loan_assistant.models import Slot, Stage
from loan_assistant.server import Router
from tests.helpers import make_bot, reference_emi, say

BASE = "I earn 80,000 a month and need a 6 lakh loan for 4 years"  # EMI 15,653 at 11.50% (rate card RC-2)
INC, AMT, TEN = Slot.INCOME.value, Slot.AMOUNT.value, Slot.TENURE.value


def slots(reply):
    return reply.state["slots"]


def quoted_bot(*extra):
    """A bot that has just produced the BASE quote (plus any further messages)."""
    bot = make_bot()
    say(bot, BASE, *extra)
    return bot


def confirming_bot():
    bot = quoted_bot("submit")
    assert bot.state("t")["stage"] == "CONFIRMING"
    return bot


class DEF11_ConsentGate(unittest.TestCase):
    """'wait, don't submit' (and other messages that merely contain the word submit) used to be read as consent
    and created a real application. Only an explicit yes - or a bare 'submit' - may write."""

    def test_refusals_containing_the_word_submit_never_write(self):
        for text in ["wait, don't submit", "I don't want to submit", "do not submit this", "never submit it", "please don't submit yet",
                     "no, don't submit", "not now", "cancel"]:
            bot = confirming_bot()
            r = bot.respond("t", text)
            self.assertEqual(bot.service.write_count, 0, text)
            self.assertEqual(r.stage, Stage.QUOTED, text)
            self.assertEqual(r.state["applications"], [], text)
            self.assertIn("I have not submitted anything", r.text, text)

    def test_questions_and_noise_keep_waiting_for_a_real_answer(self):
        for text in ["is it safe to submit?", "should I submit?", "submit now?", "again?", "hmm", "maybe", "wait", "I'd like to submit"]:
            bot = confirming_bot()
            r = bot.respond("t", text)
            self.assertEqual(bot.service.write_count, 0, text)
            self.assertEqual(r.stage, Stage.CONFIRMING, text)
            self.assertEqual(r.state["awaiting"]["kind"], "confirm_submit", text)

    def test_retry_is_not_consent_unless_a_write_actually_failed(self):
        bot = confirming_bot()
        r = bot.respond("t", "retry")
        self.assertEqual((bot.service.write_count, r.stage), (0, Stage.CONFIRMING))

    def test_explicit_consent_still_writes_exactly_once(self):
        for text in ["yes", "yes please", "confirm", "go ahead", "ok", "submit", "SUBMIT", "submit it", "yes, submit it", "go ahead and submit"]:
            bot = confirming_bot()
            r = bot.respond("t", text)
            self.assertEqual((bot.service.write_count, r.stage), (1, Stage.SUBMITTED), text)
            self.assertEqual(r.state["applications"], ["LN-100004"], text)
            self.assertEqual(bot.respond("t", text).state["applications"], ["LN-100004"], "a repeated consent must not write again")
            self.assertEqual(bot.service.write_count, 1, text)

    def test_retry_after_a_real_failure_is_consent(self):
        bot = make_bot(faults={"submit_application": 1})
        say(bot, BASE, "submit", "yes")
        self.assertEqual(bot.service.write_count, 0)
        r = bot.respond("t", "retry")
        self.assertEqual((bot.service.write_count, r.stage), (1, Stage.SUBMITTED))


class DEF12_ResetStartsAFreshApplication(unittest.TestCase):
    """After 'Reset' (web UI / POST /api/reset) the next quote was answered with 'already submitted as LN-100004' and
    no application was created - the idempotency key survived the reset. Now a new session writes a new record."""

    def chat(self, router, message):
        code, _, body = router.handle("POST", "/api/chat", json.dumps({"session_id": "web1", "message": message}).encode())
        self.assertEqual(code, 200)
        return json.loads(body)

    def test_second_application_after_reset_is_really_created(self):
        bot = make_bot()
        router = Router(bot)
        for m in [BASE, "submit", "yes"]:
            first = self.chat(router, m)
        self.assertEqual(first["state"]["applications"], ["LN-100004"])
        code, _, _ = router.handle("POST", "/api/reset", json.dumps({"session_id": "web1"}).encode())
        self.assertEqual(code, 200)
        for m in ["I earn 50,000 a month and need a 3 lakh loan for 2 years", "submit", "yes"]:
            last = self.chat(router, m)
        self.assertEqual(last["state"]["applications"], ["LN-100005"])
        self.assertIn("Application ID : LN-100005", last["reply"])
        stored = bot.store.get("LN-100005")
        self.assertEqual((stored["monthly_income"], stored["loan_amount"], stored["tenure_months"]), (50000, 300000, 24))
        self.assertEqual(bot.service.write_count, 2)

    def test_identical_details_after_reset_are_a_new_application_not_a_replay(self):
        bot = make_bot()
        say(bot, BASE, "submit", "yes")
        bot.reset("t")
        r = say(bot, BASE, "submit", "yes")
        self.assertEqual((r.stage, r.state["applications"], bot.service.write_count), (Stage.SUBMITTED, ["LN-100005"], 2))
        self.assertIn("Application ID : LN-100005", r.text)

    def test_a_retry_inside_one_conversation_is_still_idempotent(self):
        bot = make_bot()
        say(bot, BASE, "submit", "yes")
        r = say(bot, "yes", "submit")  # nothing new to confirm: the first record is reported, not duplicated
        self.assertEqual((bot.service.write_count, r.state["applications"]), (1, ["LN-100004"]))

    def test_epoch_survives_a_json_round_trip_and_a_second_reset(self):
        bot = make_bot()
        say(bot, BASE)
        self.assertEqual(bot.sessions.get("t").epoch, 0)
        bot.reset("t")
        say(bot, BASE)
        self.assertEqual(bot.sessions.get("t").epoch, 1)
        from loan_assistant.state import SessionState
        self.assertEqual(SessionState.from_dict(bot.sessions.get("t").to_dict()).epoch, 1)
        bot.reset("t")
        self.assertEqual(bot.sessions.get("t").epoch, 2)


class DEF13_RelativeChangesKeepTheirDirection(unittest.TestCase):
    """'go up by 2 lakh' set the loan to 2 lakh, 'bring it down by 1 lakh' set it to 1 lakh and 'extend the tenure by 2'
    set a 2-year tenure: a relative change was read as an absolute value (and sometimes in the wrong direction)."""

    CASES = [
        ("go up by 2 lakh", AMT, 800000), ("bring it down by 1 lakh", AMT, 500000), ("take off 1 lakh", AMT, 500000),
        ("slash the loan by 2 lakh", AMT, 400000), ("+1 lakh", AMT, 700000), ("can I get 2 lakh more?", AMT, 800000),
        ("bump up the amount by 1 lakh", AMT, 700000), ("increase the loan by 2 lakh", AMT, 800000),
        ("lengthen the tenure by 2 years", TEN, 72), ("stretch the tenure by 1 year", TEN, 60),
        ("reduce the tenure by 6 months", TEN, 42), ("reduce the tenure by 2 years", TEN, 24),
        ("increase the tenure by 2 years", TEN, 72),
    ]

    def test_relative_phrasings_apply_in_the_stated_direction(self):
        for text, slot, expected in self.CASES:
            r = quoted_bot().respond("t", text)
            self.assertEqual(slots(r)[slot], expected, text)
            q = r.state["quote"]
            self.assertEqual(q["emi"], reference_emi(q["loan_amount"], q["tenure_months"]), text)  # and the EMI was recomputed

    def test_absolute_phrasings_are_still_absolute(self):
        for text, slot, expected in [("make it 8 lakh", AMT, 800000), ("reduce the amount to 50,000", AMT, 50000),
                                     ("reduce the tenure to 24 months", TEN, 24), ("lower it to 5 lakh", AMT, 500000)]:
            self.assertEqual(slots(quoted_bot().respond("t", text))[slot], expected, text)


class DEF14_RelativeChangeNeedsAUnitAndADirection(unittest.TestCase):
    """'extend the tenure by 2' was guessed as 24 months, 'increase the tenure by 1' even shortened it to 12 months.
    A bare number is genuinely ambiguous (months or years?), so the assistant now asks - and changes nothing."""

    def test_unitless_tenure_change_is_clarified_not_guessed(self):
        for text in ["extend the tenure by 2", "increase the tenure by 1", "reduce the tenure by 1", "cut the tenure by 6"]:
            r = quoted_bot().respond("t", text)
            self.assertEqual(slots(r)[TEN], 48, text)
            self.assertIn("needs a unit", r.text, text)
            self.assertEqual(r.tool_trace, [], "nothing should be recomputed for a change that was not applied")

    def test_unknown_direction_is_asked_not_guessed(self):
        r = quoted_bot().respond("t", "change it by 2 lakh")
        self.assertEqual(slots(r)[AMT], 600000)
        self.assertIn("increase or reduce", r.text)

    def test_a_relative_change_that_leaves_the_allowed_range_is_refused_with_the_real_reason(self):
        r = quoted_bot().respond("t", "reduce the loan by 59 lakh")
        self.assertEqual(slots(r)[AMT], 600000)
        self.assertIn("would give -₹53,00,000", r.text)
        self.assertNotIn("“”", r.text)  # used to quote an empty string
        r = quoted_bot().respond("t", "extend the tenure by 5 years")
        self.assertEqual(slots(r)[TEN], 48)
        self.assertIn("would give 108 months", r.text)


class DEF15_EmiBudgetsAreNotIncomeOrAmount(unittest.TestCase):
    """'I can afford 14000 a month' / 'EMI 12000 per month' replaced the income, 'reduce the EMI by 2000' cut the loan
    by 2,000 and 'I want EMI of 12000' was rejected as a too-small loan. An EMI budget is none of the three slots."""

    PHRASES = ["I can afford 14000 a month", "EMI 12000 per month", "reduce the EMI by 2000", "I want EMI of 12000",
               "EMI should not exceed 15000", "I can afford an EMI of 20k",
               # the figure before the word EMI, "capped"/"limit" wording, "monthly payment" (found while probing the fix)
               "14000 is the EMI I can afford", "15k EMI is my limit", "my emi is capped at 12000 a month",
               "I want a loan with 12000 EMI", "12000 per month EMI please", "monthly payment of 12000",
               "the monthly EMI should be below 15000", "emi should be less than ₹15,000"]

    def test_budget_statements_change_nothing_and_say_so(self):
        for text in self.PHRASES:
            r = quoted_bot().respond("t", text)
            self.assertEqual(list(slots(r).values()), [80000, 600000, 48], text)
            self.assertTrue(r.state["quote"]["eligible"], text)
            self.assertIn("can't plan backwards from an EMI budget", r.text, text)

    def test_budget_statement_before_any_details_stores_nothing(self):
        r = make_bot().respond("t", "I can afford an EMI of 20k")
        self.assertEqual(list(slots(r).values()), [None, None, None])
        self.assertIn("can't plan backwards from an EMI budget", r.text)

    def test_questions_about_the_emi_keep_their_amount_and_tenure(self):
        for text, expected in [("what is the EMI for 5 lakh over 4 years?", [None, 500000, 48]),
                               ("Calculate EMI for 500000 for 3 years", [None, 500000, 36]),
                               ("EMI for 6 lakh, 5 years, I earn 90000 per month", [90000, 600000, 60]),
                               ("I earn 50000 monthly, EMI for 5 lakh over 5 years", [50000, 500000, 60]),
                               ("what will be the EMI if I take 800000 for 5 years, salary 90000 pm", [90000, 800000, 60])]:
            r = make_bot().respond("t", text)
            self.assertEqual(list(slots(r).values()), expected, text)
            self.assertNotIn("can't plan backwards", r.text, text)

    def test_an_emi_figure_next_to_a_real_income_keeps_the_income(self):
        r = make_bot().respond("t", "my monthly payment is 15653 and I earn 80000 a month")
        self.assertEqual(slots(r)[INC], 80000)
        self.assertIsNone(slots(r)[AMT])

    def test_normal_income_statements_are_not_mistaken_for_budgets(self):
        r = quoted_bot().respond("t", "my income is now 1 lakh per month")
        self.assertEqual(slots(r)[INC], 100000)


class DEF16_AbsurdlyLargeNumbers(unittest.TestCase):
    """A 29-digit income raised decimal.InvalidOperation (an unhandled crash in strict mode, a generic error in normal
    mode) and 28 digits printed a dozen groups of nines. Absurd figures are now rejected like any other invalid value."""

    PHRASINGS = ["I earn {n} per month", "I earn {n} a year", "I need {n} rupees", "{n} lakh", "{n} crore", "for {n} years",
                 "{n} months", "make it {n} lakh", "increase the loan by {n} lakh", "extend the tenure by {n} years",
                 "-{n} lakh", "{n} LPA", "my salary is {n}"]

    def test_no_crash_nothing_stored_and_no_digit_wall_in_the_reply(self):
        for digits in (13, 28, 29, 30, 100, 400):
            n = "9" * digits
            for text in self.PHRASINGS:
                for opening in ([], [BASE]):
                    bot = make_bot()  # strict: any internal exception fails the test
                    say(bot, *opening) if opening else None
                    before = bot.state("t")["slots"] if opening else None
                    r = bot.respond("t", text.format(n=n))
                    if before is not None:
                        self.assertEqual(slots(r), before, (digits, text))
                    else:
                        self.assertEqual(list(slots(r).values()), [None, None, None], (digits, text))
                    longest_run = max(len(run) for run in re.findall(r"\d+", r.text.replace(",", "")))
                    self.assertLessEqual(longest_run, 24, (digits, text, r.text))  # no wall of digits
                    self.assertEqual(bot.service.write_count, 0)

    def test_a_huge_amount_does_not_hide_a_valid_tenure_in_the_same_message(self):
        r = make_bot().respond("t", "I need " + "9" * 30 + " rupees for 3 years")
        self.assertEqual(list(slots(r).values()), [None, None, 36])
        self.assertIn("above the maximum loan amount", r.text)

    def test_the_reply_names_the_problem_in_words(self):
        r = make_bot().respond("t", "I earn " + "9" * 30 + " per month")
        self.assertIn("far too large to be a monthly income", r.text)
        r = make_bot().respond("t", "I need " + "9" * 30 + " rupees")
        self.assertIn("above the maximum loan amount of ₹25,00,000", r.text)
        r = quoted_bot().respond("t", "for " + "9" * 30 + " years")
        self.assertIn("That duration is longer than the maximum tenure of 84 months", r.text)


class DEF17_RateStatementsAreDeclinedHonestly(unittest.TestCase):
    """'I want 9% interest' / 'my bank offers 9%' were ignored silently (or answered 'nothing changed'). The rate comes
    from the rate card only, so the assistant now says that - and keeps the card's rate in the quote."""

    def test_custom_rates_are_not_applied_and_the_card_is_shown(self):
        for text in ["I want 9% interest", "what is the EMI at 9% for 6 lakh for 4 years?", "my bank offers 9% so give me that"]:
            r = quoted_bot().respond("t", text)
            self.assertEqual(list(slots(r).values()), [80000, 600000, 48], text)
            self.assertIn("can't be overridden here", r.text, text)
            self.assertEqual((r.state["quote"]["annual_rate_pct"], r.state["quote"]["emi"]), ("11.50", 15653), text)
            self.assertNotIn("9.00%", r.text, text)

    def test_percent_before_any_details_does_not_become_a_slot(self):
        r = make_bot().respond("t", "I want a loan at 9%")
        self.assertEqual(list(slots(r).values()), [None, None, None])
        self.assertIn("can't be overridden here", r.text)


class DEF18_BareNumberWhilePeriodIsPending(unittest.TestCase):
    """After 'I earn 80000' (per month or per year?) the answer '90000' was stored as a LOAN AMOUNT while the period
    question about the old figure stayed open. The newest income statement now supersedes the pending one."""

    def test_new_figure_replaces_the_pending_income_and_nothing_else_is_stored(self):
        bot = make_bot()
        say(bot, "I earn 80000")
        r = bot.respond("t", "90000")
        self.assertEqual(list(slots(r).values()), [None, None, None])
        self.assertEqual(r.state["awaiting"]["kind"], "income_period")
        self.assertIn("Is ₹90,000 your income per month or per year?", r.text)
        self.assertNotIn("₹80,000", r.text)
        self.assertEqual(slots(bot.respond("t", "monthly"))[INC], 90000)

    def test_change_during_a_pending_period_question_is_not_read_as_income(self):
        bot = quoted_bot("actually my salary is 90k")  # asks: per month or per year?
        r = bot.respond("t", "make it 8 lakh")
        self.assertEqual(list(slots(r).values()), [80000, 800000, 48])
        self.assertEqual(r.state["awaiting"]["kind"], "income_period")
        self.assertIn("Is ₹90,000 your income per month or per year?", r.text)


class DEF19_PerAnnumPerMonthAbbreviations(unittest.TestCase):
    """'7.2 lakh p.a.' left the income period open and the answer 'p.m.' was not understood (only 'pm'/'per month' were)."""

    def test_p_a_in_a_full_statement_converts_to_monthly(self):
        r = make_bot().respond("t", "i earn 7.2 lakh p.a., need 1 lakh for 12 months")
        self.assertEqual(list(slots(r).values()), [60000, 100000, 12])
        self.assertEqual(r.stage, Stage.QUOTED)

    def test_answers_to_the_period_question(self):
        for answer, income in [("p.m.", 80000), ("p.a.", 6667), ("per annum", 6667), ("monthly", 80000)]:
            bot = make_bot()
            say(bot, "I earn 80000")
            r = bot.respond("t", answer)
            self.assertEqual(slots(r)[INC], income, answer)
            self.assertIsNone(r.state["awaiting"] and r.state["awaiting"]["kind"] == "income_period" or None, answer)


class DEF20_RelativeIncomeIsNotGuessed(unittest.TestCase):
    """'raise my income by 10k per month' asked about the tenure and 'my salary increased by 10000' REPLACED the income
    with ₹10,000. The assistant cannot apply a difference to an income, so it asks for the new figure."""

    def test_income_differences_are_declined_and_the_old_income_is_kept(self):
        for text in ["raise my income by 10k per month", "my salary increased by 10000", "reduce my income by 5000"]:
            r = quoted_bot().respond("t", text)
            self.assertEqual(list(slots(r).values()), [80000, 600000, 48], text)
            self.assertIn("can't add or subtract a difference from your income", r.text, text)
            self.assertTrue(r.state["quote"]["eligible"], text)


class DEF21_StatusPhrasings(unittest.TestCase):
    """'status', 'check status' and 'is my loan approved?' after a submission fell through to 'I didn't understand'."""

    def test_status_of_my_application_after_submitting(self):
        for text in ["status", "check status", "what's the status of my loan", "is my loan approved?", "status of my application"]:
            bot = make_bot()
            say(bot, BASE, "submit", "yes")
            r = bot.respond("t", text)
            self.assertIn("Application LN-100004 was found", r.text, text)
            self.assertEqual([t.name for t in r.tool_trace], ["get_application_status"], text)

    def test_without_a_known_application_the_assistant_asks_instead_of_inventing_an_id(self):
        for opening in ([], [BASE]):
            bot = make_bot()
            if opening:
                say(bot, *opening)
            r = bot.respond("t", "status of my loan")
            self.assertIn("Which application?", r.text)
            self.assertEqual(r.tool_trace, [])

    def test_explicit_ids_still_work_and_unknown_ids_are_reported(self):
        self.assertIn("LN-100001 was found", make_bot().respond("t", "status LN-100001").text)
        self.assertIn("couldn't find an application with ID LN-999999", make_bot().respond("t", "status LN-999999").text)


class DEF22_SubmitWhilePeriodAnswerIsPending(unittest.TestCase):
    """With 'per month or per year?' still open, 'submit' said 'There is nothing to submit yet - I need your income,
    loan amount and tenure first', which is false. It now says what is really missing and writes nothing."""

    def test_submit_is_blocked_with_the_true_reason_and_resumes_after_the_answer(self):
        bot = make_bot()
        say(bot, BASE, "actually my salary is 90k", "make it 8 lakh")
        for text in ["submit", "yes"]:
            r = bot.respond("t", text)
            self.assertIn("I can't submit yet — I still need to know whether your income is per month or per year", r.text, text)
            self.assertEqual((bot.service.write_count, r.stage), (0, Stage.QUOTED), text)
        r = bot.respond("t", "monthly")
        self.assertEqual(list(slots(r).values()), [90000, 800000, 48])
        self.assertEqual(r.state["quote"]["emi"], reference_emi(800000, 48))
        self.assertEqual(bot.respond("t", "submit").stage, Stage.CONFIRMING)
        r = bot.respond("t", "yes")
        self.assertEqual(r.state["applications"], ["LN-100004"])
        stored = bot.store.get("LN-100004")
        self.assertEqual((stored["monthly_income"], stored["loan_amount"], stored["tenure_months"], stored["emi"]),
                         (90000, 800000, 48, reference_emi(800000, 48)))


class DEF23_UnsupportedQuestionAfterAQuote(unittest.TestCase):
    """After a quote, 'can I prepay?' / 'blah blah' was answered with the generic hint only; the user was never told
    the message had not been understood (before a quote the apology was already printed)."""

    def test_the_apology_appears_after_a_quote_too(self):
        for text in ["can I prepay?", "which tenure is best?", "blah blah"]:
            r = quoted_bot().respond("t", text)
            self.assertTrue(r.text.startswith("Sorry, I didn't understand that."), text)
            self.assertEqual(list(slots(r).values()), [80000, 600000, 48], text)

    def test_understood_questions_are_not_apologised_for(self):
        r = quoted_bot().respond("t", "what is the total amount payable?")
        self.assertNotIn("didn't understand", r.text)
        self.assertIn("total payable", r.text)


class DEF24_RateQuestionsDoNotChangeTheTenure(unittest.TestCase):
    """'interest rate for 84 months' (no question mark) changed the tenure to 84 months and re-quoted; a tenure that is
    only the subject of a rate question must be looked up, not stored."""

    def test_rate_question_without_a_question_mark(self):
        r = quoted_bot().respond("t", "interest rate for 84 months")
        self.assertEqual(slots(r)[TEN], 48)
        self.assertIn("For a tenure of 84 months (7 years) the rate is 12.50% p.a. (rate card RC-3, 49–84 months).", r.text)
        names = [t.name for t in r.tool_trace]
        self.assertIn("lookup_interest_rate", names)
        self.assertNotIn("calculate_emi", names)  # the quote was not recomputed

    def test_rate_question_next_to_other_details_keeps_the_details(self):
        r = make_bot().respond("t", "I earn 80000 monthly and need 6 lakh. What is the interest rate for 5 years?")
        self.assertEqual(list(slots(r).values()), [80000, 600000, 60])  # a lone question would be only a lookup; here 5 years is also offered as the tenure
        r = quoted_bot().respond("t", "what is the interest rate for 5 years?")
        self.assertEqual(slots(r)[TEN], 48)
        self.assertIn("12.50% p.a.", r.text)

    def test_a_rate_question_with_all_three_details_quotes_and_answers(self):
        r = make_bot().respond("t", "I earn 80000 monthly, need 6 lakh for 4 years, and what's the interest rate?")
        self.assertEqual((list(slots(r).values()), r.stage), ([80000, 600000, 48], Stage.QUOTED))
        self.assertIn("R-RATE-01", r.text)
        self.assertEqual(r.state["quote"]["emi"], 15653)


class DEF25_ZeroTenureWording(unittest.TestCase):
    """'0' as a tenure said '0 months or 0 months are both outside the allowed range' (the same number twice)."""

    def test_zero_is_not_a_duration(self):
        bot = make_bot()
        say(bot, "I earn 80000 monthly, 6 lakh loan")
        for text in ["0", "0 months", "0 years"]:
            r = bot.respond("t", text)
            self.assertIsNone(slots(r)[TEN], text)
            self.assertIn("The tenure must be a positive number", r.text, text)
            self.assertNotIn("0 months or 0 months", r.text, text)


if __name__ == "__main__":
    unittest.main()
