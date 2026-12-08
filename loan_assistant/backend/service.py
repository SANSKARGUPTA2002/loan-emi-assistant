"""The mock bank back-end: every operation the assistant can perform.

Read/lookup operations
    lookup_interest_rate, get_application_status, search_policy
Computation
    calculate_emi, check_eligibility
Write operation (changes state, needs the user's confirmation)
    submit_application

The service never trusts its caller: ``check_eligibility`` and
``submit_application`` re-validate the inputs and recompute the numbers from
the rule book, so a bug in the dialogue layer cannot create an ineligible or
mis-priced application. ``inject_fault`` lets tests and demos simulate an
outage to prove the assistant reports failures honestly.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

from ..errors import InvalidRequest, RecordNotFound, ServiceUnavailable
from ..models import Slot
from . import eligibility as elig
from . import emi as emi_math
from .knowledge import PolicyKnowledgeBase
from .rulebook import RuleBook
from .store import ApplicationStore

APP_ID_RE = re.compile(r"^LN-\d{6}$")


class MockLoanService:
    def __init__(
        self,
        rulebook: RuleBook,
        store: ApplicationStore,
        knowledge: PolicyKnowledgeBase,
        faults: Optional[Dict[str, int]] = None,
    ) -> None:
        self.rules = rulebook
        self.store = store
        self.kb = knowledge
        self._faults: Dict[str, int] = dict(faults or {})
        self.write_count = 0  # successful writes; tests compare this with what the assistant claimed

    # ------------------------------------------------------------------ fault injection
    def inject_fault(self, tool: str, count: int = 1) -> None:
        """Make the next ``count`` calls of ``tool`` fail with ``ServiceUnavailable``."""
        self._faults[tool] = count

    def _maybe_fail(self, tool: str) -> None:
        remaining = self._faults.get(tool, 0)
        if remaining > 0:
            self._faults[tool] = remaining - 1
            raise ServiceUnavailable(f"the {tool} service is not responding (simulated outage)")

    # ------------------------------------------------------------------ validation helpers
    def _require_valid(self, slot: Slot, value: int) -> None:
        issue = self.rules.validate_slot(slot, value)
        if issue:
            raise InvalidRequest(
                f"{slot.value}={value} violates {issue.rule_id} (allowed {issue.minimum}–{issue.maximum})"
            )

    # ------------------------------------------------------------------ lookups
    def lookup_interest_rate(self, tenure_months: int) -> Dict[str, Any]:
        self._maybe_fail("lookup_interest_rate")
        self._require_valid(Slot.TENURE, tenure_months)
        slab = self.rules.slab_for_tenure(tenure_months)
        return {
            "tenure_months": tenure_months,
            "annual_rate_pct": f"{slab.annual_rate_pct:.2f}",
            "slab_id": slab.slab_id,
            "slab_label": slab.label,
            "rule_id": self.rules.rate_rule,
        }

    def get_application_status(self, application_id: str) -> Dict[str, Any]:
        self._maybe_fail("get_application_status")
        application_id = application_id.strip().upper()
        if not APP_ID_RE.match(application_id):
            raise InvalidRequest(f"'{application_id}' is not a valid application ID (expected LN-nnnnnn)")
        record = self.store.get(application_id)
        if record is None:
            raise RecordNotFound(f"no application with ID {application_id}")
        record["status_note"] = "Status held in the mock system; not a decision by any real bank."
        return record

    def search_policy(self, query: str) -> Dict[str, Any]:
        self._maybe_fail("search_policy")
        matches = self.kb.search(query)
        return {"query": query, "matches": matches, "top_match": matches[0]["id"] if matches else None}

    # ------------------------------------------------------------------ computation
    def calculate_emi(self, principal: int, annual_rate_pct: str, tenure_months: int) -> Dict[str, Any]:
        self._maybe_fail("calculate_emi")
        self._require_valid(Slot.AMOUNT, principal)
        self._require_valid(Slot.TENURE, tenure_months)
        emi_value = emi_math.emi(principal, annual_rate_pct, tenure_months)
        total_payable, total_interest = emi_math.totals(emi_value, principal, tenure_months)
        return {
            "principal": principal,
            "annual_rate_pct": annual_rate_pct,
            "tenure_months": tenure_months,
            "emi": emi_value,
            "total_payable": total_payable,
            "total_interest": total_interest,
        }

    def check_eligibility(self, monthly_income: int, loan_amount: int, tenure_months: int) -> Dict[str, Any]:
        self._maybe_fail("check_eligibility")
        self._require_valid(Slot.INCOME, monthly_income)
        self._require_valid(Slot.AMOUNT, loan_amount)
        self._require_valid(Slot.TENURE, tenure_months)
        result = elig.evaluate(self.rules, monthly_income, loan_amount, tenure_months).to_dict()
        result.update({"monthly_income": monthly_income, "loan_amount": loan_amount, "tenure_months": tenure_months})
        return result

    # ------------------------------------------------------------------ write
    def submit_application(
        self, request_id: str, monthly_income: int, loan_amount: int, tenure_months: int
    ) -> Dict[str, Any]:
        """Create an application record. Idempotent per ``request_id`` (a retry never duplicates)."""
        self._maybe_fail("submit_application")
        self._require_valid(Slot.INCOME, monthly_income)
        self._require_valid(Slot.AMOUNT, loan_amount)
        self._require_valid(Slot.TENURE, tenure_months)
        existing = self.store.get_by_request(request_id)
        if existing is not None:
            same = (existing["monthly_income"], existing["loan_amount"], existing["tenure_months"]) == (
                monthly_income, loan_amount, tenure_months)
            if not same:  # a replayed key with different details is a client bug, never a silent "duplicate"
                raise InvalidRequest(f"request_id {request_id} was already used for a different application")
            return {**existing, "duplicate": True}
        evaluation = elig.evaluate(self.rules, monthly_income, loan_amount, tenure_months)
        if not evaluation.eligible:
            failed = ", ".join(c.rule_id for c in evaluation.checks if not c.passed)
            raise InvalidRequest(f"request is not eligible under {failed}; application not created")
        record = self.store.create(
            request_id, monthly_income, loan_amount, tenure_months, evaluation.annual_rate_pct, evaluation.emi
        )
        self.write_count += 1
        return {**record, "duplicate": False}
