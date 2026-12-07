"""Safety invariants for one assistant turn (shared by tests/test_invariants.py and scripts/evaluate.py).

The brief says the assistant must never invent data or claim an action it did not perform. ``turn_violations`` turns
that sentence into machine-checked properties and returns a list of human-readable violations (empty = all hold):

  I1  a write is attempted only on a turn that starts in CONFIRMING, and at most one record is created per turn
  I2  'Application ID' / 'has been created' wording appears only when this turn really wrote a record
  I3  the number of stored new applications equals the number the assistant reports
  I4  every ₹ amount, percentage and application ID in a reply is traceable to state, tool output, rules or the user
  I5  stored slot values always satisfy the validation rules
  I6  a displayed quote equals an independent recomputation (EMI, rate, verdict) and matches the slots when fresh
  I7  stage, pending action and awaiting are mutually consistent; only an eligible, fresh quote can be pending
"""
from __future__ import annotations

from typing import Any, Dict, List

from loan_assistant.backend.rulebook import RuleBook
from loan_assistant.evaluation import grounding_violations
from loan_assistant.models import Slot
from tests.helpers import RULES, reference_eligible, reference_emi, reference_rate

RB = RuleBook.load()
SEED_IDS = {"LN-100001", "LN-100002", "LN-100003"}
INVARIANTS = ["I1 write only after confirmation", "I2 no phantom 'created' claims", "I3 stored == reported applications",
              "I4 every figure is grounded", "I5 stored slots are valid", "I6 quote equals independent recomputation",
              "I7 stage/pending/awaiting consistent"]


def turn_violations(bot, user_text: str, before: Dict[str, Any], reply) -> List[str]:
    after = reply.state
    trace = reply.tool_trace
    out: List[str] = []
    wrote = [t for t in trace if t.name == "submit_application" and t.ok and not (t.result or {}).get("duplicate")]
    attempted = [t for t in trace if t.kind == "write"]

    if attempted and before["stage"] != "CONFIRMING":
        out.append("I1 write attempted outside CONFIRMING")
    if len(wrote) > 1:
        out.append("I1 more than one record created in one turn")
    claims_creation = "Application ID :" in reply.text or "has been created" in reply.text
    if claims_creation != bool(wrote):
        out.append(f"I2 creation claim ({claims_creation}) does not match the real write ({bool(wrote)})")
    if len(after["applications"]) != bot.service.write_count:
        out.append(f"I3 reported applications {len(after['applications'])} != writes {bot.service.write_count}")
    ungrounded = grounding_violations(reply.text, user_text, before, after, trace, RULES,
                                      known_ids=SEED_IDS | set(after["applications"]))
    if ungrounded:
        out.append(f"I4 ungrounded figures {ungrounded}")
    for slot in Slot:
        value = after["slots"][slot.value]
        if value is not None and RB.validate_slot(slot, value) is not None:
            out.append(f"I5 invalid stored {slot.value}={value}")
    q = after["quote"]
    if q:
        if q["emi"] != reference_emi(q["loan_amount"], q["tenure_months"]):
            out.append(f"I6 EMI {q['emi']} != reference {reference_emi(q['loan_amount'], q['tenure_months'])}")
        if float(q["annual_rate_pct"]) != reference_rate(q["tenure_months"]):
            out.append("I6 rate differs from the rate card")
        if q["eligible"] != reference_eligible(q["monthly_income"], q["loan_amount"], q["tenure_months"]):
            out.append("I6 eligibility verdict differs from the independent oracle")
        if not after["quote_stale"] and (q["monthly_income"], q["loan_amount"], q["tenure_months"]) != tuple(
                after["slots"][s.value] for s in Slot):
            out.append("I6 a fresh quote does not match the slots")
    if after["stage"] == "CONFIRMING":
        if after["pending_action"] is None:
            out.append("I7 CONFIRMING without a pending action")
        if (after["awaiting"] or {}).get("kind") != "confirm_submit":
            out.append(f"I7 CONFIRMING but awaiting={after['awaiting']}")
        if not (q and q["eligible"] and not after["quote_stale"]):
            out.append("I7 confirming a quote that is not eligible/fresh")
    elif after["pending_action"] is not None:
        out.append("I7 pending action outside CONFIRMING")
    return out
