"""Tests for the mock back-end: application store, service operations, fault injection and the tool registry."""
import os
import tempfile
import unittest

from loan_assistant.backend.knowledge import PolicyKnowledgeBase
from loan_assistant.backend.rulebook import RuleBook
from loan_assistant.backend.service import MockLoanService
from loan_assistant.backend.store import ApplicationStore
from loan_assistant.errors import InvalidRequest, RecordNotFound, ServiceUnavailable
from loan_assistant.tools import ToolRegistry
from tests.helpers import FIXED_TIME


def make_service(faults=None, db=":memory:"):
    rb = RuleBook.load()
    store = ApplicationStore(db, clock=lambda: FIXED_TIME)
    return MockLoanService(rb, store, PolicyKnowledgeBase.load(rb), faults=faults)


class StoreTests(unittest.TestCase):
    def test_seeded_with_three_synthetic_records(self):
        store = ApplicationStore(":memory:")
        self.assertEqual(store.count(), 3)
        rec = store.get("LN-100002")
        self.assertEqual((rec["status"], rec["loan_amount"], rec["emi"]), ("UNDER_REVIEW", 1_200_000, 26_998))
        self.assertTrue(rec["synthetic_seed"])
        self.assertIsNone(store.get("LN-999999"))

    def test_new_ids_follow_the_seeds_and_are_deterministic(self):
        store = ApplicationStore(":memory:", clock=lambda: FIXED_TIME)
        a = store.create("r1", 90_000, 800_000, 60, "12.50", 17_998)
        b = store.create("r2", 90_000, 700_000, 60, "12.50", 15_749)
        self.assertEqual((a["application_id"], b["application_id"]), ("LN-100004", "LN-100005"))
        self.assertEqual(a["created_at"], "2026-11-30T10:00:00")
        self.assertFalse(a["synthetic_seed"])

    def test_file_database_persists_and_does_not_reseed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "loans.db")
            first = ApplicationStore(path)
            first.create("r1", 90_000, 800_000, 60, "12.50", 17_998)
            first.close()
            second = ApplicationStore(path)
            self.assertEqual(second.count(), 4)
            self.assertIsNotNone(second.get("LN-100004"))
            second.close()


class ServiceTests(unittest.TestCase):
    def test_lookup_interest_rate(self):
        data = make_service().lookup_interest_rate(36)
        self.assertEqual((data["annual_rate_pct"], data["slab_id"], data["slab_label"]), ("11.50", "RC-2", "25–48 months"))

    def test_lookup_rejects_tenure_outside_the_rules(self):
        with self.assertRaises(InvalidRequest):
            make_service().lookup_interest_rate(120)

    def test_calculate_and_eligibility_agree(self):
        svc = make_service()
        emi = svc.calculate_emi(600_000, "11.50", 48)
        elig = svc.check_eligibility(80_000, 600_000, 48)
        self.assertEqual(emi["emi"], elig["emi"])
        self.assertEqual(emi["emi"], 15_653)
        self.assertTrue(elig["eligible"])

    def test_submit_creates_exactly_one_record_and_is_idempotent(self):
        svc = make_service()
        first = svc.submit_application("req-1", 90_000, 800_000, 60)
        again = svc.submit_application("req-1", 90_000, 800_000, 60)
        self.assertFalse(first["duplicate"])
        self.assertTrue(again["duplicate"])
        self.assertEqual(first["application_id"], again["application_id"])
        self.assertEqual(svc.write_count, 1)
        self.assertEqual(svc.store.count(), 4)

    def test_a_replayed_request_id_with_different_details_is_refused_not_reported_as_a_duplicate(self):
        """Returning the OLD record for NEW details would show the user somebody else's application."""
        svc = make_service()
        svc.submit_application("req-1", 90_000, 800_000, 60)
        for different in [(90_000, 700_000, 60), (90_000, 800_000, 48), (95_000, 800_000, 60)]:
            with self.assertRaises(InvalidRequest, msg=different):
                svc.submit_application("req-1", *different)
        self.assertEqual((svc.write_count, svc.store.count()), (1, 4))

    def test_submit_refuses_an_ineligible_request_even_if_the_caller_asks(self):
        svc = make_service()
        with self.assertRaises(InvalidRequest):
            svc.submit_application("req-x", 20_000, 200_000, 36)  # income below R-INC-01
        self.assertEqual(svc.write_count, 0)
        self.assertEqual(svc.store.count(), 3)

    def test_status_lookup(self):
        svc = make_service()
        self.assertEqual(svc.get_application_status("ln-100001")["status"], "SUBMITTED")  # case-insensitive
        with self.assertRaises(RecordNotFound):
            svc.get_application_status("LN-999999")
        with self.assertRaises(InvalidRequest):
            svc.get_application_status("LN-12")

    def test_fault_injection_fails_n_times_then_recovers(self):
        svc = make_service(faults={"submit_application": 2})
        for _ in range(2):
            with self.assertRaises(ServiceUnavailable):
                svc.submit_application("req-1", 90_000, 800_000, 60)
        self.assertEqual(svc.write_count, 0)  # a failed call wrote nothing
        self.assertFalse(svc.submit_application("req-1", 90_000, 800_000, 60)["duplicate"])
        self.assertEqual(svc.write_count, 1)

    def test_policy_search(self):
        data = make_service().search_policy("what is the minimum income")
        self.assertEqual(data["top_match"], "R-INC-01")
        self.assertIsNone(make_service().search_policy("tell me a joke")["top_match"])


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.svc = make_service()
        self.tools = ToolRegistry(self.svc)

    def test_exposes_function_calling_schemas(self):
        names = {s["name"]: s for s in self.tools.schemas()}
        self.assertEqual(set(names), {"lookup_interest_rate", "calculate_emi", "check_eligibility",
                                      "search_policy", "get_application_status", "submit_application"})
        self.assertEqual(names["submit_application"]["kind"], "write")
        self.assertIn("tenure_months", names["lookup_interest_rate"]["parameters"]["properties"])
        self.assertEqual(sorted(names["submit_application"]["parameters"]["required"]),
                         ["loan_amount", "monthly_income", "request_id", "tenure_months"])

    def test_write_tool_is_refused_without_confirmation_and_nothing_is_written(self):
        args = {"request_id": "r", "monthly_income": 90_000, "loan_amount": 800_000, "tenure_months": 60}
        result = self.tools.call("submit_application", args)  # confirmed defaults to False
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "confirmation_required")
        self.assertEqual(self.svc.write_count, 0)
        self.assertEqual(self.svc.store.count(), 3)
        self.assertTrue(self.tools.call("submit_application", args, confirmed=True).ok)
        self.assertEqual(self.svc.write_count, 1)

    def test_argument_validation(self):
        bad_calls = [
            ("lookup_interest_rate", {}),                                   # missing
            ("lookup_interest_rate", {"tenure_months": 36, "extra": 1}),    # unexpected
            ("lookup_interest_rate", {"tenure_months": "36"}),              # wrong type
            ("lookup_interest_rate", {"tenure_months": 0}),                 # below schema minimum
            ("lookup_interest_rate", {"tenure_months": True}),              # bool is not an integer here
            ("calculate_emi", {"principal": 100000, "annual_rate_pct": "abc", "tenure_months": 12}),  # pattern
        ]
        for name, args in bad_calls:
            result = self.tools.call(name, args)
            self.assertFalse(result.ok, (name, args))
            self.assertEqual(result.error_code, "invalid_request", (name, args))

    def test_backend_errors_become_failed_results_not_exceptions(self):
        r = self.tools.call("get_application_status", {"application_id": "LN-999999"})
        self.assertEqual((r.ok, r.error_code), (False, "record_not_found"))
        svc = make_service(faults={"lookup_interest_rate": 1})
        r = ToolRegistry(svc).call("lookup_interest_rate", {"tenure_months": 36})
        self.assertEqual((r.ok, r.error_code), (False, "service_unavailable"))

    def test_trace_records_every_call_per_turn(self):
        self.tools.begin_turn()
        self.tools.call("lookup_interest_rate", {"tenure_months": 36})
        self.tools.call("get_application_status", {"application_id": "LN-999999"})
        self.assertEqual([(t.name, t.ok) for t in self.tools.trace],
                         [("lookup_interest_rate", True), ("get_application_status", False)])
        self.assertIn("lookup_interest_rate(tenure_months=36)", self.tools.trace[0].one_line())
        self.tools.begin_turn()
        self.assertEqual(self.tools.trace, [])

    def test_unknown_tool_is_a_programming_error(self):
        with self.assertRaises(KeyError):
            self.tools.call("delete_everything", {})


if __name__ == "__main__":
    unittest.main()
