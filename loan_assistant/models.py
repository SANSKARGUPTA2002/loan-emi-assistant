"""Shared data models (enums and dataclasses) used by every module.

Money is always whole rupees (``int``), tenure is always whole months
(``int``) and interest rates are strings such as ``"11.50"`` so they survive
JSON round-trips without float drift.
"""
from __future__ import annotations

import enum
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


class Slot(str, enum.Enum):
    """The three details the assistant must collect (assignment Appendix A, group 151)."""

    INCOME = "monthly_income"
    AMOUNT = "loan_amount"
    TENURE = "tenure_months"


SLOT_ORDER: List[Slot] = [Slot.INCOME, Slot.AMOUNT, Slot.TENURE]
SLOT_LABEL: Dict[Slot, str] = {
    Slot.INCOME: "monthly income",
    Slot.AMOUNT: "loan amount",
    Slot.TENURE: "tenure",
}


class Stage(str, enum.Enum):
    """Coarse position in the conversation (see docs/diagrams/state_machine.svg)."""

    NEW = "NEW"
    COLLECTING = "COLLECTING"
    QUOTED = "QUOTED"
    CONFIRMING = "CONFIRMING"
    SUBMITTED = "SUBMITTED"


class Intent(str, enum.Enum):
    """Dialogue acts the NLU can recognise."""

    GREET = "greet"
    THANKS = "thanks"
    GOODBYE = "goodbye"
    HELP = "help"
    RESET = "reset"
    SUMMARY = "summary"
    RETRY = "retry"
    REQUEST_QUOTE = "request_quote"
    PROVIDE_DETAILS = "provide_details"
    CORRECT = "correct_details"
    ASK_POLICY = "ask_policy"
    CHECK_STATUS = "check_status"
    SUBMIT = "submit_application"
    CONFIRM = "confirm"
    DENY = "deny"
    UNSUPPORTED_PRODUCT = "unsupported_product"
    OUT_OF_SCOPE = "out_of_scope"
    UNKNOWN = "unknown"


# --------------------------------------------------------------------------- NLU output
@dataclass
class Entity:
    """One slot value found in a user message."""

    slot: Slot
    value: Optional[int]  # absolute value, or the delta when ``relative`` is set
    raw: str
    relative: Optional[str] = None  # None | "add" | "sub"
    period: Optional[str] = None  # income only: "monthly" | "annual" | None (unknown)
    needs_period: bool = False  # income given without saying per month / per year
    assumed_by_question: bool = False  # role/period taken from the question just asked
    candidates: List[int] = field(default_factory=list)  # tenure in months when the unit is missing
    source: str = "explicit"  # "explicit" | "awaiting" | "default"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["slot"] = self.slot.value
        return d


@dataclass
class Awaiting:
    """What the assistant asked last, so the next bare reply can be interpreted."""

    kind: str  # "slot" | "income_period" | "confirm_submit"
    slot: Optional[Slot] = None
    data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "slot": self.slot.value if self.slot else None, "data": dict(self.data)}

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> Optional["Awaiting"]:
        if not d:
            return None
        return cls(kind=d["kind"], slot=Slot(d["slot"]) if d.get("slot") else None, data=dict(d.get("data") or {}))


@dataclass
class NLUResult:
    text: str
    acts: List[Intent]
    entities: List[Entity]
    flags: Dict[str, Any] = field(default_factory=dict)

    @property
    def primary(self) -> Intent:
        return self.acts[0] if self.acts else Intent.UNKNOWN

    def to_dict(self) -> Dict[str, Any]:
        return {
            "acts": [a.value for a in self.acts],
            "entities": [e.to_dict() for e in self.entities],
            "flags": {k: v for k, v in self.flags.items()},
        }


# --------------------------------------------------------------------------- quote
@dataclass
class RuleCheck:
    rule_id: str
    name: str
    passed: bool
    detail: str


@dataclass
class Quote:
    """Everything the assistant tells the user about one set of inputs."""

    version: int
    monthly_income: int
    loan_amount: int
    tenure_months: int
    annual_rate_pct: str
    slab_id: str
    slab_label: str
    emi: int
    total_payable: int
    total_interest: int
    emi_to_income_pct: str
    max_emi_allowed: int
    eligible: bool
    checks: List[RuleCheck] = field(default_factory=list)
    max_amount_same_tenure: Optional[int] = None
    min_tenure_same_amount: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> Optional["Quote"]:
        if not d:
            return None
        d = dict(d)
        d["checks"] = [RuleCheck(**c) for c in d.get("checks", [])]
        return cls(**d)

    def failed_rules(self) -> List[RuleCheck]:
        return [c for c in self.checks if not c.passed]


# --------------------------------------------------------------------------- tool trace + reply
@dataclass
class ToolTrace:
    name: str
    kind: str  # "read" | "compute" | "write"
    args: Dict[str, Any]
    ok: bool
    result: Optional[Dict[str, Any]] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def one_line(self) -> str:
        args = ", ".join(f"{k}={v}" for k, v in self.args.items())
        if self.ok:
            summary = _summarise(self.result)
            return f"{self.name}({args}) -> {summary}"
        return f"{self.name}({args}) -> ERROR {self.error_code}: {self.error_message}"


def _summarise(result: Optional[Dict[str, Any]]) -> str:
    if not result:
        return "ok"
    keys = ("annual_rate_pct", "emi", "eligible", "application_id", "status", "top_match")
    parts = [f"{k}={result[k]}" for k in keys if k in result]
    return ", ".join(parts) if parts else "ok"


@dataclass
class BotReply:
    text: str
    stage: Stage
    awaiting: Optional[Awaiting]
    suggestions: List[str]
    tool_trace: List[ToolTrace]
    nlu: Optional[Dict[str, Any]]
    state: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reply": self.text,
            "stage": self.stage.value,
            "awaiting": self.awaiting.to_dict() if self.awaiting else None,
            "suggestions": list(self.suggestions),
            "tool_calls": [t.to_dict() for t in self.tool_trace],
            "nlu": self.nlu,
            "state": self.state,
        }
