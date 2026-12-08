"""Tool layer: a function-calling style registry in front of the mock service.

Each tool has a name, a description, a ``kind`` and a JSON-schema-like
parameter definition - the same shape an LLM function-calling API expects, so
the Phase II LLM planner can reuse this registry unchanged. The registry:

* validates arguments against the schema before the handler runs,
* refuses to run a ``write`` tool unless the caller passes ``confirmed=True``
  (the dialogue manager only does that after the user says yes), and
* records every call in a per-turn trace that is shown in transcripts.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .backend.service import MockLoanService
from .errors import BackendError, ConfirmationRequired, InvalidRequest
from .models import ToolTrace


@dataclass
class ToolSpec:
    name: str
    description: str
    kind: str  # "read" | "compute" | "write"
    properties: Dict[str, Dict[str, Any]]
    required: List[str]
    handler: Callable[..., Dict[str, Any]]

    def schema(self) -> Dict[str, Any]:
        """Function-calling schema (what an LLM planner would be shown in Phase II)."""
        return {
            "name": self.name,
            "description": self.description,
            "kind": self.kind,
            "parameters": {"type": "object", "properties": self.properties, "required": self.required},
        }


@dataclass
class ToolResult:
    ok: bool
    name: str
    data: Optional[Dict[str, Any]] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None


def _validate_args(spec: ToolSpec, args: Dict[str, Any]) -> None:
    for name in spec.required:
        if name not in args:
            raise InvalidRequest(f"{spec.name}: missing argument '{name}'")
    for name, value in args.items():
        if name not in spec.properties:
            raise InvalidRequest(f"{spec.name}: unexpected argument '{name}'")
        prop = spec.properties[name]
        kind = prop["type"]
        if kind == "integer":
            if not isinstance(value, int) or isinstance(value, bool):
                raise InvalidRequest(f"{spec.name}: '{name}' must be an integer")
            if "minimum" in prop and value < prop["minimum"]:
                raise InvalidRequest(f"{spec.name}: '{name}' must be >= {prop['minimum']}")
        elif kind == "string":
            if not isinstance(value, str):
                raise InvalidRequest(f"{spec.name}: '{name}' must be a string")
            if "pattern" in prop and not re.match(prop["pattern"], value):
                raise InvalidRequest(f"{spec.name}: '{name}' does not match {prop['pattern']}")


class ToolRegistry:
    def __init__(self, service: MockLoanService) -> None:
        self.service = service
        self._tools: Dict[str, ToolSpec] = {}
        self.trace: List[ToolTrace] = []
        self._register_defaults()

    # ------------------------------------------------------------------ registration
    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def _register_defaults(self) -> None:
        s = self.service
        pos_int = {"type": "integer", "minimum": 1}
        self.register(ToolSpec(
            "lookup_interest_rate",
            "Look up the annual interest rate for a tenure from the sample rate card.",
            "read", {"tenure_months": dict(pos_int, description="Tenure in months")}, ["tenure_months"],
            s.lookup_interest_rate))
        self.register(ToolSpec(
            "calculate_emi",
            "Compute the monthly EMI, total payable and total interest (reducing-balance formula).",
            "compute",
            {"principal": dict(pos_int, description="Loan amount in rupees"),
             "annual_rate_pct": {"type": "string", "pattern": r"^\d+(\.\d+)?$", "description": "e.g. '11.50'"},
             "tenure_months": dict(pos_int)},
            ["principal", "annual_rate_pct", "tenure_months"], s.calculate_emi))
        self.register(ToolSpec(
            "check_eligibility",
            "Apply the sample eligibility rules and, if the EMI limit fails, compute alternatives.",
            "compute",
            {"monthly_income": dict(pos_int), "loan_amount": dict(pos_int), "tenure_months": dict(pos_int)},
            ["monthly_income", "loan_amount", "tenure_months"], s.check_eligibility))
        self.register(ToolSpec(
            "search_policy",
            "Retrieve passages from the sample policy sheet that answer a question (returns cited passage IDs).",
            "read", {"query": {"type": "string"}}, ["query"], s.search_policy))
        self.register(ToolSpec(
            "get_application_status",
            "Look up a submitted application by its ID (format LN-nnnnnn).",
            "read", {"application_id": {"type": "string"}}, ["application_id"], s.get_application_status))
        self.register(ToolSpec(
            "submit_application",
            "Create a (mock) loan application. WRITE: requires the user's explicit confirmation.",
            "write",
            {"request_id": {"type": "string", "description": "Idempotency key: retries never duplicate"},
             "monthly_income": dict(pos_int), "loan_amount": dict(pos_int), "tenure_months": dict(pos_int)},
            ["request_id", "monthly_income", "loan_amount", "tenure_months"], s.submit_application))

    # ------------------------------------------------------------------ introspection
    def names(self) -> List[str]:
        return list(self._tools)

    def schemas(self) -> List[Dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    def kind_of(self, name: str) -> str:
        return self._tools[name].kind

    # ------------------------------------------------------------------ execution
    def begin_turn(self) -> None:
        self.trace = []

    def call(self, name: str, args: Dict[str, Any], confirmed: bool = False) -> ToolResult:
        spec = self._tools[name]  # an unknown tool is a programming error, not a user error
        started = time.perf_counter()
        try:
            if spec.kind == "write" and not confirmed:
                raise ConfirmationRequired(f"{name} changes state and needs the user's confirmation first")
            _validate_args(spec, args)
            data = spec.handler(**args)
            result = ToolResult(True, name, data=data)
        except BackendError as exc:
            result = ToolResult(False, name, error_code=exc.code, error_message=str(exc))
        elapsed = (time.perf_counter() - started) * 1000
        self.trace.append(ToolTrace(
            name=name, kind=spec.kind, args=dict(args), ok=result.ok, result=result.data,
            error_code=result.error_code, error_message=result.error_message, ms=round(elapsed, 3)))
        return result
