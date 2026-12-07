"""Safety invariants checked on every scenario turn and on thousands of random conversation turns.

The invariants themselves (I1-I7) are defined in tests/invariants.py so the evaluation script can reuse them.
"""
import random
import unittest

from loan_assistant.evaluation import grounding_violations
from loan_assistant.scenarios import load_scenarios
from tests.fuzzing import random_conversation
from tests.helpers import RULES, make_bot
from tests.invariants import SEED_IDS, turn_violations


def check_turn(test, bot, session, user_text, before, reply, context=""):
    violations = turn_violations(bot, user_text, before, reply)
    test.assertEqual(violations, [], f"{context} user={user_text!r}\nreply={reply.text}")


class GroundingCheckerHasTeeth(unittest.TestCase):
    """Invariant I4 is only worth something if the checker really reports a figure that came from nowhere.
    These tests tamper with a real reply and expect exactly the tampered figure to be reported (the mutation check
    showed that a checker that accepts everything used to go unnoticed)."""

    TEXT = "I earn 80,000 a month and need a 6 lakh loan for 4 years"

    def setUp(self):
        self.bot = make_bot()
        self.before = self.bot.state("g")
        self.reply = self.bot.respond("g", self.TEXT)

    def violations(self, reply_text, user_text=None):
        return grounding_violations(reply_text, self.TEXT if user_text is None else user_text, self.before, self.reply.state,
                                    self.reply.tool_trace, RULES, known_ids=SEED_IDS)

    def test_the_untouched_reply_is_fully_grounded(self):
        self.assertIn("₹15,653", self.reply.text)
        self.assertEqual(self.violations(self.reply.text), [])

    def test_an_invented_rupee_figure_is_reported(self):
        self.assertEqual(self.violations(self.reply.text.replace("₹15,653", "₹15,654")), ["₹15,654"])
        self.assertEqual(self.violations("Your EMI is ₹7,777."), ["₹7,777"])

    def test_an_invented_percentage_is_reported(self):
        self.assertEqual(self.violations(self.reply.text.replace("11.50%", "9.25%")), ["9.25%"])

    def test_an_invented_application_id_is_reported(self):
        self.assertEqual(self.violations(self.reply.text + " Your application is LN-123456."), ["LN-123456"])
        self.assertEqual(self.violations("See LN-100002."), [])  # a seeded record is a known source

    def test_sources_that_are_allowed(self):
        self.assertEqual(self.violations("Total ₹6,00,000 and ₹80,000."), [])                       # state
        self.assertEqual(self.violations("The gap is ₹5,20,000."), [])                              # ₹6,00,000 − ₹80,000, both grounded
        self.assertEqual(self.violations("Together ₹6,80,000."), [])                                # ₹6,00,000 + ₹80,000
        self.assertEqual(self.violations("About ₹1,00,000.", user_text="my salary is 12 lakh per annum"), [])  # annual / 12 of the user's figure
        self.assertEqual(self.violations("Up to ₹25,00,000."), [])                                  # a number in the rule book
        self.assertEqual(self.violations("You said ₹3,33,333.", user_text="I need 3,33,333"), [])    # typed by the user

    def test_a_figure_that_is_not_the_documented_conversion_is_still_reported(self):
        self.assertEqual(self.violations("About ₹1,00,001.", user_text="my salary is 12 lakh per annum"), ["₹1,00,001"])


class ScenarioInvariants(unittest.TestCase):
    def test_every_turn_of_every_scenario_satisfies_the_invariants(self):
        for scn in load_scenarios():
            bot = make_bot(faults=scn.get("faults"))
            sid = f"inv-{scn['id']}"
            for n, step in enumerate(scn["turns"], 1):
                text = step["user"] * int(step.get("user_repeat", 1))
                before = bot.state(sid)
                reply = bot.respond(sid, text)
                check_turn(self, bot, sid, text, before, reply, context=f"[{scn['id']} turn {n}]")


class RandomConversations(unittest.TestCase):
    """Seeded, so a failure is reproducible: the same 400 conversations are replayed on every run."""

    def test_invariants_hold_over_random_conversations(self):
        rng = random.Random(20261130)
        turns = 0
        for convo in range(400):
            faults = rng.choice([None, None, None, {"submit_application": 1}, {"calculate_emi": 1}, {"lookup_interest_rate": 2}])
            bot = make_bot(faults=faults)
            sid = f"fuzz-{convo}"
            for step, text in enumerate(random_conversation(rng, 14)):
                before = bot.state(sid)
                reply = bot.respond(sid, text)  # strict mode: any internal exception fails the test
                check_turn(self, bot, sid, text, before, reply, context=f"[convo {convo} step {step} faults={faults}]")
                turns += 1
            bot.close()
        self.assertEqual(turns, 400 * 14)

    def test_the_random_walk_really_reaches_the_write_path(self):
        """Guards against a vacuous fuzz test: many conversations must reach CONFIRMING and complete a submission."""
        rng = random.Random(7)
        writes = confirmations = 0
        for convo in range(300):
            bot = make_bot()
            for text in random_conversation(rng, 12):
                reply = bot.respond("s", text)
                confirmations += reply.stage.value == "CONFIRMING"
            writes += bot.service.write_count
        self.assertGreater(confirmations, 100)
        self.assertGreater(writes, 20)


if __name__ == "__main__":
    unittest.main()
