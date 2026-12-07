"""Conversation state: JSON round trip, on-disk persistence across a 'restart', reset semantics."""
import json
import os
import tempfile
import unittest

from loan_assistant.models import Stage
from loan_assistant.state import SessionState, SessionStore
from tests.helpers import make_bot, reference_emi, say


class RoundTrip(unittest.TestCase):
    def test_full_state_survives_json(self):
        bot = make_bot()
        say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit")
        state = bot.sessions.get("t")
        clone = SessionState.from_dict(json.loads(json.dumps(state.to_dict())))
        self.assertEqual(clone.to_dict(), state.to_dict())
        self.assertEqual(clone.stage, Stage.CONFIRMING)
        self.assertEqual(clone.quote.emi, 17_998)
        self.assertEqual(clone.pending_action["quote_version"], 1)


class Persistence(unittest.TestCase):
    def test_conversation_resumes_after_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = make_bot(sessions_dir=tmp)
            say(first, "I need a loan", "50000", session="alice")
            first.close()
            self.assertTrue(os.path.exists(os.path.join(tmp, "alice.json")))

            second = make_bot(sessions_dir=tmp)  # a brand-new process would do exactly this
            self.assertEqual(second.state("alice")["slots"]["monthly_income"], 50_000)
            reply = say(second, "5 lakh", "3 years", session="alice")
            self.assertEqual(reply.stage, Stage.QUOTED)
            self.assertEqual(reply.state["quote"]["emi"], 16_488)

    def test_session_ids_are_isolated(self):
        bot = make_bot()
        say(bot, "I earn 90k a month. I need 8 lakh for 5 years", session="a")
        say(bot, "I need a loan", session="b")
        self.assertEqual(bot.state("a")["stage"], "QUOTED")
        self.assertEqual(bot.state("b")["stage"], "COLLECTING")
        self.assertIsNone(bot.state("b")["slots"]["loan_amount"])

    def test_unsafe_session_ids_cannot_escape_the_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(tmp)
            state = store.get("../../etc/passwd")
            store.save(state)
            self.assertEqual(os.listdir(tmp), ["______etc_passwd.json"])


class Reset(unittest.TestCase):
    def test_new_quote_clears_the_quote_but_keeps_submitted_applications(self):
        bot = make_bot()
        say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes")
        reply = say(bot, "new quote")
        self.assertEqual(reply.stage, Stage.COLLECTING)
        self.assertEqual(reply.state["slots"], {"monthly_income": None, "loan_amount": None, "tenure_months": None})
        self.assertIsNone(reply.state["quote"])
        self.assertEqual(reply.state["applications"], ["LN-100004"])

    def test_a_new_quote_after_reset_can_be_submitted_again(self):
        bot = make_bot()
        say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes", "new quote")
        reply = say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes")
        self.assertEqual(reply.state["applications"], ["LN-100004", "LN-100005"])

    def test_correction_after_submission_starts_a_new_quote_and_keeps_the_old_application(self):
        bot = make_bot()
        say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes")
        reply = say(bot, "make it 6 lakh")
        self.assertEqual(reply.stage, Stage.QUOTED)
        self.assertIn("LN-100004 stays exactly as submitted", reply.text)
        self.assertEqual(bot.service.store.get("LN-100004")["loan_amount"], 800_000)
        self.assertEqual(bot.service.write_count, 1)
        self.assertEqual(reply.state["quote"]["emi"], 13_499)


class FailureRecovery(unittest.TestCase):
    def test_an_internal_error_rolls_back_the_turn_and_keeps_earlier_details(self):
        from loan_assistant import LoanAssistant
        from loan_assistant.assistant import GENERIC_ERROR
        from loan_assistant.config import Settings

        bot = LoanAssistant(Settings(), strict=False)
        say(bot, "I earn 80,000 a month", "I need 6 lakh")
        good = bot.state("t")
        real_handle = bot.dialogue.handle

        def crash_half_way(state, text):  # mutate the state, then blow up
            state.slots["tenure_months"] = 999
            raise RuntimeError("simulated bug")

        bot.dialogue.handle = crash_half_way
        reply = bot.respond("t", "3 years")
        self.assertEqual(reply.text, GENERIC_ERROR)
        self.assertEqual(bot.state("t"), good)  # nothing from the failed turn leaked into the state
        bot.dialogue.handle = real_handle
        recovered = say(bot, "3 years")  # the conversation simply carries on
        self.assertEqual(recovered.state["slots"]["tenure_months"], 36)
        self.assertEqual(recovered.state["quote"]["emi"], reference_emi(600_000, 36))

    def test_strict_mode_surfaces_the_error(self):
        bot = make_bot()
        bot.dialogue.handle = lambda state, text: (_ for _ in ()).throw(RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            bot.respond("t", "hi")


class Interactions(unittest.TestCase):
    def test_yes_to_the_offer_asks_for_confirmation_instead_of_writing(self):
        bot = make_bot()
        reply = say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "yes")
        self.assertEqual(reply.stage, Stage.CONFIRMING)
        self.assertEqual(bot.service.write_count, 0)

    def test_yes_with_no_open_question_is_harmless(self):
        bot = make_bot()
        reply = say(bot, "yes")
        self.assertEqual(bot.service.write_count, 0)
        self.assertEqual(reply.stage, Stage.COLLECTING)

    def test_cancelling_keeps_the_quote(self):
        bot = make_bot()
        reply = say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "no")
        self.assertEqual(reply.stage, Stage.QUOTED)
        self.assertIn("I have not submitted anything", reply.text)
        self.assertEqual(reply.state["quote"]["emi"], 17_998)
        self.assertEqual(bot.service.write_count, 0)

    def test_an_unrelated_question_keeps_the_confirmation_open(self):
        bot = make_bot()
        reply = say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "how is EMI calculated?")
        self.assertEqual(reply.stage, Stage.CONFIRMING)
        self.assertIn("[M-EMI-01]", reply.text)
        self.assertIn("still waiting for your answer", reply.text)
        self.assertEqual(bot.service.write_count, 0)

    def test_rate_what_if_does_not_change_the_tenure(self):
        bot = make_bot()
        reply = say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "what is the interest rate for 3 years?")
        self.assertEqual(reply.state["slots"]["tenure_months"], 60)
        self.assertIn("For a tenure of 36 months (3 years) the rate is 11.50%", reply.text)

    def test_status_without_an_id_uses_the_last_application_or_asks(self):
        bot = make_bot()
        self.assertIn("Which application?", say(bot, "what is the status of my application").text)
        reply = say(bot, "LN-100003")
        self.assertIn("Application LN-100003 was found", reply.text)
        say(bot, "I earn 90k a month. I need 8 lakh for 5 years", "submit", "yes")
        self.assertIn("Application LN-100004 was found", say(bot, "status of my application").text)


if __name__ == "__main__":
    unittest.main()
