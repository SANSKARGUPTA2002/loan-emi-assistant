"""End-to-end conversation tests.

Every file in scenarios/ becomes one test (so a failing conversation is named in the test report), plus tests that
the scenario set satisfies the assignment's minimums and that the scenario runner itself can detect failures.
"""
import copy
import re
import unittest

from loan_assistant.scenarios import load_scenarios, run_scenario, render_transcript

SCENARIOS = load_scenarios()


def _slug(text: str, limit: int = 44) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug if len(slug) <= limit else slug[:limit].rsplit("_", 1)[0]  # cut at a word boundary


class ScenarioTests(unittest.TestCase):
    """Test methods are generated below, one per scenario file."""


def _make_test(scenario):
    def test(self):
        result = run_scenario(scenario)
        failures = [
            f"turn {n} ({t.user[:40]!r}): {c.name}: expected {c.expected!r}, actual {c.actual!r}"
            for n, t in enumerate(result.turns, 1) for c in t.checks if not c.ok
        ]
        self.assertEqual(failures, [], "\n" + "\n".join(failures) + "\n\n" + render_transcript(result))
        self.assertGreater(result.check_count, 0)
    return test


for _scn in SCENARIOS:
    setattr(ScenarioTests, f"test_{_scn['id']}_{_slug(_scn['title'])}", _make_test(_scn))


class AssignmentMinimums(unittest.TestCase):
    """The brief asks for >=5 use cases (>=1 multi-turn, >=1 correction), >=5 scenario tests and >=2 negative/edge tests."""

    def kinds(self, kind):
        return [s for s in SCENARIOS if s["kind"] == kind]

    def test_five_distinct_use_cases(self):
        use_cases = self.kinds("use_case")
        self.assertGreaterEqual(len(use_cases), 5)
        self.assertEqual(len({s["title"] for s in use_cases}), len(use_cases))
        for s in use_cases:  # D1 table columns
            for field in ("goal", "prior_context", "expected_action", "expected_response", "success_condition"):
                self.assertTrue(s.get(field), f"{s['id']} lacks {field}")

    def test_at_least_one_multi_turn_use_case_and_one_user_correction(self):
        use_cases = self.kinds("use_case")
        self.assertTrue(any(len(s["turns"]) >= 3 for s in use_cases))
        corrections = [s for s in use_cases if any("correct_details" in t.get("expect", {}).get("acts_include", []) for t in s["turns"])]
        self.assertTrue(corrections)

    def test_negative_and_edge_scenarios_exist(self):
        self.assertGreaterEqual(len(self.kinds("failure")) + len(self.kinds("edge")), 2)
        self.assertGreaterEqual(len(SCENARIOS), 7)  # rubric: at least seven tests with expected/actual results

    def test_every_failure_type_named_in_the_brief_is_covered(self):
        text = " ".join(s["title"].lower() + " " + s["goal"].lower() for s in SCENARIOS)
        for needle in ["unavailable", "no matching record", "ambiguous", "service outage", "out-of-scope"]:
            self.assertIn(needle, text, needle)

    def test_the_use_cases_cover_lookup_write_confirmation_and_correction(self):
        tools = {t for s in self.kinds("use_case") for turn in s["turns"] for t in turn.get("expect", {}).get("tools", [])}
        self.assertTrue({"lookup_interest_rate", "get_application_status", "search_policy"} <= tools)  # lookups
        self.assertIn("submit_application", tools)  # write


class Reproducibility(unittest.TestCase):
    def test_transcripts_are_byte_for_byte_reproducible(self):
        """The report claims deterministic transcripts: two independent runs must render identical text."""
        first = [render_transcript(run_scenario(s)) for s in SCENARIOS]
        second = [render_transcript(run_scenario(s)) for s in SCENARIOS]
        self.assertEqual(first, second)


class RunnerCanFail(unittest.TestCase):
    """A scenario runner that cannot fail proves nothing: corrupt expectations and check that it notices."""

    def test_wrong_expectations_are_reported(self):
        scenario = copy.deepcopy(next(s for s in SCENARIOS if s["id"] == "UC1"))
        expect = scenario["turns"][0]["expect"]
        expect["quote"]["emi"] = 15_652          # off by one rupee
        expect["tools"] = ["calculate_emi"]      # wrong tool sequence
        expect["reply_contains"].append("this sentence is never produced")
        expect["stage"] = "CONFIRMING"
        result = run_scenario(scenario)
        self.assertFalse(result.passed)
        failed = {c.name for t in result.turns for c in t.checks if not c.ok}
        self.assertTrue({"quote.emi", "tool calls (in order)", "stage"} <= failed)
        self.assertTrue(any("never produced" in n for n in failed))

    def test_transcript_contains_user_assistant_and_tool_lines(self):
        result = run_scenario(next(s for s in SCENARIOS if s["id"] == "UC1"))
        md = render_transcript(result)
        for needle in ["# UC1", "**User:**", "**Assistant**", "[tool] calculate_emi", "PASS"]:
            self.assertIn(needle, md)


if __name__ == "__main__":
    unittest.main()
