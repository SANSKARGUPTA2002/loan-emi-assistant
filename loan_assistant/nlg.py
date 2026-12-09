"""Response generation (NLG): turns structured results into text.

Every number, ID, rule and rate in a reply is passed in from the state or a
tool result - nothing is invented here. The module is only templates plus
formatting, which is what keeps replies grounded and reproducible.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Set

from .backend.rulebook import RuleBook, ValidationIssue
from .formatting import inr, months_text, pct
from .models import SLOT_LABEL, SLOT_ORDER, Quote, Slot, Stage
from .state import SessionState

# --------------------------------------------------------------------------- small formatters


def clip(text: Any, limit: int = 24) -> str:
    """The user's own words echoed back, shortened so that a 400-digit "number" cannot fill the screen."""
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def fmt_slot(slot: Slot, value: Optional[int], short: bool = False) -> str:
    if value is None:
        return "not given yet"
    if slot == Slot.INCOME:
        return inr(value) if short else f"{inr(value)} per month"
    if slot == Slot.AMOUNT:
        return inr(value)
    return months_text(value)


# --------------------------------------------------------------------------- openers / social
def welcome(rb: RuleBook) -> str:
    return (
        f"Hi! I'm the {rb.product_name} assistant. I work with sample (synthetic) rules and a mock bank system, "
        "so nothing I do is real. I can work out your EMI and eligibility, and recompute if you change the amount "
        "or tenure.\nI need three details: your gross monthly income, the loan amount and the tenure. "
        "You can give them all at once, e.g. “I earn 80,000 a month and need 6 lakh for 4 years”."
    )


def greet() -> str:
    return "Hello!"


def thanks() -> str:
    return "You're welcome!"


def goodbye() -> str:
    return "Goodbye! Come back any time for another quote."


def help_text(rb: RuleBook) -> str:
    return (
        "Here is what I can do:\n"
        "  • Quote: tell me your monthly income, the loan amount and the tenure (all at once or one by one).\n"
        "  • Change: “make it 8 lakh instead”, “what about 5 years?”, “increase the loan by 1 lakh”.\n"
        "  • Rules: “what's the minimum income?”, “how is EMI calculated?”, “what's the interest rate?”.\n"
        "  • Apply: say “submit” once you have an eligible quote (I always ask you to confirm first).\n"
        "  • Status: “status of LN-100001”.   • “summary” shows what I have; “new quote” starts over.\n"
        f"Limits: {inr(rb.min_amount)}–{inr(rb.max_amount)}, {rb.min_tenure}–{rb.max_tenure} months."
    )


def reset_text() -> str:
    return "Okay — I've cleared the current quote. Applications you already submitted stay in the system."


def request_quote_intro() -> str:
    return "Sure, I can calculate that. I'll ask for three details, one at a time (or give me all of them in one message)."


def empty_input() -> str:
    return "I didn't receive any text. Please type your message."


def too_long(limit: int) -> str:
    return f"That message is too long for me to read reliably (limit {limit} characters). Please shorten it."


def unknown(count: int) -> str:
    base = "Sorry, I didn't understand that."
    if count >= 2:
        base += " Examples: “I earn 80,000 a month and need 6 lakh for 4 years”, “make it 8 lakh”, “what's the interest rate?” or “help”."
    return base


def out_of_scope() -> str:
    return (
        "That's outside what I can help with. I only handle EMI and eligibility for the sample personal loan: "
        "give me your monthly income, loan amount and tenure, or ask about the loan rules."
    )


def unsupported_product(kind: str, rb: RuleBook) -> str:
    return (
        f"Sorry — “{kind}” isn't available here. This assistant only covers the {rb.product_name} "
        f"({inr(rb.min_amount)}–{inr(rb.max_amount)}, {rb.min_tenure}–{rb.max_tenure} months). "
        "I can still check a personal-loan EMI and eligibility for you."
    )


# --------------------------------------------------------------------------- slot questions
def ask_slot(slot: Slot, rb: RuleBook) -> str:
    if slot == Slot.INCOME:
        return ("What is your gross monthly income (before tax)? "
                "For example “60000”, “60k per month” or “12 lakh per year”.")
    if slot == Slot.AMOUNT:
        return (f"How much do you want to borrow? The {rb.product_name} covers "
                f"{inr(rb.min_amount)}–{inr(rb.max_amount)}. For example “5 lakh”.")
    return (f"For how long would you like to repay it? Allowed: {rb.min_tenure}–{rb.max_tenure} months "
            f"({rb.min_tenure // 12}–{rb.max_tenure // 12} years). For example “3 years” or “36 months”.")


def period_question(value: int) -> str:
    return f"Is {inr(value)} your income per month or per year? Please reply “monthly” or “yearly”."


def ask_application_id() -> str:
    return "Which application? Please give the application ID, e.g. “LN-100001”."


def change_without_value(target: str, rb: RuleBook) -> str:
    if target == Slot.AMOUNT.value:
        return f"What should the new loan amount be? ({inr(rb.min_amount)}–{inr(rb.max_amount)}, e.g. “8 lakh”)"
    if target == Slot.TENURE.value:
        return f"What should the new tenure be? ({rb.min_tenure}–{rb.max_tenure} months, e.g. “5 years” or “60 months”)"
    if target == Slot.INCOME.value:
        return "What is your new gross monthly income? (e.g. “90000 per month”)"
    return "What would you like to change — the loan amount or the tenure — and to what value?"


# --------------------------------------------------------------------------- slot feedback
def slot_changes(changes: Sequence[Dict[str, Any]]) -> str:
    """changes: [{slot, old, new, note}] -> acknowledgement text."""
    if not changes:
        return ""
    first_time = [c for c in changes if c["old"] is None]
    updated = [c for c in changes if c["old"] is not None]
    lines: List[str] = []
    if first_time:
        parts = [f"{SLOT_LABEL[c['slot']]} {fmt_slot(c['slot'], c['new'], short=True)}" for c in first_time]
        lines.append("Got it — " + ", ".join(parts) + ".")
    for c in updated:
        lines.append(
            f"Updated {SLOT_LABEL[c['slot']]}: {fmt_slot(c['slot'], c['old'], short=True)} → "
            f"{fmt_slot(c['slot'], c['new'], short=True)}."
        )
    return "\n".join(lines)


def unchanged(slot: Slot, value: int) -> str:
    return f"The {SLOT_LABEL[slot]} is already {fmt_slot(slot, value)}, so nothing changed."


def inferred_tenure(raw: str, months: int, unit: str, rb: RuleBook) -> str:
    """Explain how a unit-less tenure was read (the allowed range left only one valid reading)."""
    n = clip(raw.strip())
    if unit == "years":
        return (f"I read “{n}” as {months_text(months)}, because {n} months would be below the "
                f"{rb.min_tenure}-month minimum. Tell me if you meant something else.")
    return (f"I read “{n}” as {months_text(months)}, because {n} years would be above the "
            f"{rb.max_tenure // 12}-year maximum. Tell me if you meant something else.")


def income_period_assumed(value: int) -> str:
    return f"I took {inr(value)} as your income per month, since I asked for monthly income. Correct me if it is yearly."


def relative_missing(slot: Slot) -> str:
    return f"I can't adjust the {SLOT_LABEL[slot]} by a difference because I don't have a current value yet. Please give the value itself."


HUGE = 10 ** 12  # figures this large are echoed as "that figure" instead of printing dozens of digits


def validation_error(issue: ValidationIssue, rb: RuleBook, raw: str = "") -> str:
    slot = issue.slot
    huge = abs(issue.value) >= HUGE
    if issue.kind == "not_positive":
        return f"The {SLOT_LABEL[slot]} must be a positive number — “{clip(raw)}” isn't valid. Please give a valid value."
    if slot == Slot.AMOUNT:
        side = "below the minimum" if issue.kind == "too_low" else "above the maximum"
        limit = rb.min_amount if issue.kind == "too_low" else rb.max_amount
        hint = ""
        if issue.kind == "too_low" and issue.value < 1000:
            hint = " (if you meant lakhs, say e.g. “5 lakh”)"
        shown = "That figure" if huge else inr(issue.value)
        return (f"{shown} is {side} loan amount of {inr(limit)} (rule {issue.rule_id}){hint}. "
                f"Please give an amount between {inr(rb.min_amount)} and {inr(rb.max_amount)}.")
    if slot == Slot.TENURE:
        side = "shorter than the minimum" if issue.kind == "too_low" else "longer than the maximum"
        limit = rb.min_tenure if issue.kind == "too_low" else rb.max_tenure
        shown = "That duration" if huge else months_text(issue.value)
        return (f"{shown} is {side} tenure of {limit} months (rule {issue.rule_id}). "
                f"Please choose between {rb.min_tenure} and {rb.max_tenure} months ({rb.min_tenure // 12}–{rb.max_tenure // 12} years).")
    shown = "That figure is far too large to be a monthly income" if huge else f"{inr(issue.value)} per month doesn't look like a valid monthly income"
    return (f"{shown} (rule {issue.rule_id} accepts "
            f"{inr(issue.minimum or 0)}–{inr(issue.maximum or 0)} per month). Please check the figure and tell me again.")


def relative_result_invalid(slot: Slot, direction: str, delta: int, current: int, result: int,
                            issue: ValidationIssue, rb: RuleBook) -> str:
    verb = "Increasing" if direction == "add" else "Reducing"
    change = "that much" if abs(delta) >= HUGE else fmt_slot(slot, delta, short=True)
    outcome = "a figure that large" if abs(result) >= HUGE else fmt_slot(slot, result, short=True)
    head = (f"{verb} the {SLOT_LABEL[slot]} by {change} (from {fmt_slot(slot, current, short=True)}) "
            f"would give {outcome}, which isn't allowed")
    if issue.kind == "not_positive":  # the generic text would quote an empty string
        return f"{head}: the {SLOT_LABEL[slot]} must stay a positive number. Please ask for a smaller change, or give the new value itself."
    return f"{head}. {validation_error(issue, rb)}"


def neither_tenure_valid(raw: str, candidates: Sequence[int], rb: RuleBook) -> str:
    return (f"“{clip(raw)}” doesn't work as a tenure: {months_text(candidates[0])} or {months_text(candidates[1])} are both outside "
            f"the allowed {rb.min_tenure}–{rb.max_tenure} months. Please give a tenure such as “3 years” or “36 months”.")


# --------------------------------------------------------------------------- clarifications
def ambiguous_numbers(numbers: Sequence[str]) -> str:
    n = ", ".join(f"“{clip(x)}”" for x in numbers)
    ex = clip(numbers[0])
    return (f"I'm not sure what {n} refers to. Please add a unit — e.g. “{ex} lakh” (loan amount), "
            f"“{ex} years” (tenure) or “{ex}k per month” (income).")


def relative_unit_missing(numbers: Sequence[str]) -> str:
    ex = clip(numbers[0])
    one = ex.strip() == "1"
    years, months = ("year", "month") if one else ("years", "months")
    return (f"By how much exactly? “{ex}” needs a unit — for example “by {ex} {years}” or “by {ex} {months}” for the tenure, "
            f"or “by {ex} lakh” for the loan amount.")


def ambiguous_direction(items: Sequence[Dict[str, str]]) -> str:
    first = items[0]
    label = SLOT_LABEL[Slot(first["slot"])]
    raw = clip(first["raw"])
    return (f"Should I increase or reduce the {label} by {raw}? Please say, for example, "
            f"“increase the {label} by {raw}” or “reduce the {label} by {raw}”.")


def relative_income_unsupported() -> str:
    return ("I can't add or subtract a difference from your income — please tell me your new monthly income "
            "(for example “90000 per month”).")


def submit_waits_for_income_period() -> str:
    return "I can't submit yet — I still need to know whether your income is per month or per year."


def range_ambiguity(pairs: Sequence[Sequence[str]]) -> str:
    shown = " and ".join(f"{a}–{b}" for a, b in pairs)
    return f"I need one exact value, not a range ({shown}). Which single value should I use?"


def conflicting_values(conflicts: Dict[str, List[str]]) -> str:
    parts = []
    for slot_value, raws in conflicts.items():
        label = SLOT_LABEL[Slot(slot_value)]
        parts.append(f"the {label} (" + " vs ".join(f"“{clip(r)}”" for r in raws) + ")")
    return "You gave two different values for " + " and ".join(parts) + ". Which one should I use?"


def fractional_tenure(raw: str) -> str:
    return f"A tenure must be a whole number of months, and “{clip(raw)}” isn't. Please give it in months, e.g. “20 months”."


def emi_budget_unsupported() -> str:
    return ("I can't plan backwards from an EMI budget yet — I calculate the EMI from an amount and a tenure. "
            "If a quote isn't eligible I'll show the largest amount that fits your income. Tell me an amount and tenure to try.")


def rate_override(rb: RuleBook) -> str:
    return ("The interest rate comes from the sample rate card (it depends on the tenure) and can't be overridden here: "
            f"{rb.rate_table_text()}.")


# --------------------------------------------------------------------------- quote
def _status_word(ok: bool) -> str:
    return "ELIGIBLE ✓" if ok else "NOT ELIGIBLE ✗"


def recheck_note(changed: Set[Slot]) -> str:
    parts = []
    if Slot.TENURE in changed:
        parts.append("the interest rate (looked up again for the new tenure)")
    if changed & {Slot.AMOUNT, Slot.TENURE}:
        parts.append("the EMI")
    parts.append("your eligibility")
    if len(parts) == 1:
        tail = "your eligibility (the rate and EMI don't depend on income)"
    elif len(parts) == 2:
        tail = " and ".join(parts)
    else:
        tail = ", ".join(parts[:-1]) + " and " + parts[-1]
    if changed == {Slot.AMOUNT}:
        tail += "; the rate is unchanged"
    return f"Re-checked because of this change: {tail}."


def quote_diff(prev: Quote, cur: Quote) -> str:
    lines = []
    if prev.monthly_income != cur.monthly_income:
        lines.append(f"  • Monthly income: {inr(prev.monthly_income)} → {inr(cur.monthly_income)}")
    if prev.loan_amount != cur.loan_amount:
        lines.append(f"  • Loan amount: {inr(prev.loan_amount)} → {inr(cur.loan_amount)}")
    if prev.tenure_months != cur.tenure_months:
        lines.append(f"  • Tenure: {prev.tenure_months} → {cur.tenure_months} months")
    if prev.annual_rate_pct != cur.annual_rate_pct:
        lines.append(f"  • Interest rate: {pct(prev.annual_rate_pct)} → {pct(cur.annual_rate_pct)}")
    if prev.emi != cur.emi:
        delta = cur.emi - prev.emi
        lines.append(f"  • EMI: {inr(prev.emi)} → {inr(cur.emi)} ({'+' if delta > 0 else '−'}{inr(abs(delta))})")
    if prev.eligible != cur.eligible:
        lines.append(f"  • Eligibility: {_status_word(prev.eligible)} → {_status_word(cur.eligible)}")
    if not lines:
        return ""
    return "What changed since the previous quote:\n" + "\n".join(lines)


def quote_text(q: Quote, rb: RuleBook, previous: Optional[Quote] = None) -> str:
    foir = f"{rb.foir_cap * 100:.0f}%"
    out = [f"Here is your sample quote ({rb.product_name}, synthetic data):"]
    out.append(f"  • Loan amount : {inr(q.loan_amount)}")
    out.append(f"  • Tenure      : {months_text(q.tenure_months)}")
    out.append(f"  • Interest    : {pct(q.annual_rate_pct)} p.a. (rate card {q.slab_id}, {q.slab_label})")
    out.append(f"  • Monthly EMI : {inr(q.emi)}")
    out.append(f"  • Total interest {inr(q.total_interest)} · total payable {inr(q.total_payable)}")
    out.append(f"  • EMI vs income: {q.emi_to_income_pct}% of {inr(q.monthly_income)}/month (limit {foir} = {inr(q.max_emi_allowed)})")
    out.append(f"Eligibility: {_status_word(q.eligible)}")
    passed = [c.rule_id for c in q.checks if c.passed]
    failed = [c for c in q.checks if not c.passed]
    for c in failed:
        out.append(f"  ✗ {c.rule_id}: {c.detail}")
    if passed:
        out.append(f"  ✓ Passed: {', '.join(passed)}")
    if not q.eligible:
        failed_ids = {c.rule_id for c in failed}
        if rb.income_rule in failed_ids:
            out.append(f"  No change to the amount or tenure can fix {rb.income_rule}; only a higher income would.")
        elif q.max_amount_same_tenure or q.min_tenure_same_amount:
            out.append("What would work under the same rules:")
            if q.max_amount_same_tenure:
                out.append(f"  • Keep {q.tenure_months} months → borrow up to {inr(q.max_amount_same_tenure)}.")
            else:
                out.append(f"  • Keep {q.tenure_months} months → even the minimum loan of {inr(rb.min_amount)} doesn't fit.")
            if q.min_tenure_same_amount:
                out.append(f"  • Keep {inr(q.loan_amount)} → choose a tenure of {months_text(q.min_tenure_same_amount)}.")
            else:
                out.append(f"  • Keep {inr(q.loan_amount)} → no allowed tenure brings the EMI under the limit.")
        else:
            out.append("  Nothing within the allowed amounts and tenures fits this income under the EMI limit.")
    text = "\n".join(out)
    if previous is not None:
        diff = quote_diff(previous, q)
        if diff:
            text = diff + "\n\n" + text
    return text


def quote_options(q: Quote) -> str:
    if q.eligible:
        return "You can change the amount, tenure or income, ask about the rules, or say “submit” to apply."
    return "Change the amount, tenure or income to see a new quote, or ask about the rules."


# --------------------------------------------------------------------------- submission
def confirm_prompt(q: Quote) -> str:
    return (
        "Please confirm. I will create this sample loan application in the mock bank system:\n"
        f"  • {inr(q.loan_amount)} for {months_text(q.tenure_months)} at {pct(q.annual_rate_pct)} p.a. — EMI {inr(q.emi)}\n"
        f"  • Monthly income on record: {inr(q.monthly_income)}\n"
        "Nothing is sent to a real bank. Reply “yes” to confirm or “no” to cancel (you can also change a detail first)."
    )


def confirm_reminder() -> str:
    return "I'm still waiting for your answer: reply “yes” to submit the application or “no” to cancel."


def confirmation_withdrawn() -> str:
    return "Since you're changing a detail, I've withdrawn the confirmation request — nothing was submitted."


def cancelled() -> str:
    return "Okay — I have not submitted anything. Your quote is unchanged; say “submit” when you're ready, or change a detail."


def submit_success(record: Dict[str, Any]) -> str:
    return (
        "Done — your sample application has been created in the mock system.\n"
        f"  • Application ID : {record['application_id']}\n"
        f"  • Status         : {record['status']} (mock system)\n"
        f"  • Details        : {inr(record['loan_amount'])} · {record['tenure_months']} months · "
        f"{pct(record['annual_rate_pct'])} · EMI {inr(record['emi'])}\n"
        f"  • Created at     : {record['created_at']}\n"
        f"Next: check it any time with “status {record['application_id']}”, or say “new quote” to start another."
    )


def already_submitted(application_id: str) -> str:
    return (f"This quote was already submitted as {application_id}, so I haven't created a second application. "
            "Change a detail for a new quote, or say “new quote”.")


def submit_failed(message: str) -> str:
    return (
        f"I couldn't submit the application: {message}. Nothing was saved, so there is no application ID.\n"
        "Say “retry” to try again or “no” to cancel."
    )


def submit_rejected(message: str) -> str:
    return f"The mock system rejected the application: {message}. Nothing was saved. Please adjust the quote and try again."


def cannot_submit_no_quote() -> str:
    return "There is nothing to submit yet — I need your income, loan amount and tenure first."


def cannot_submit_ineligible(q: Quote) -> str:
    failed = ", ".join(c.rule_id for c in q.checks if not c.passed)
    return f"I can't submit this quote because it isn't eligible ({failed}). Adjust the amount or tenure first."


def new_quote_after_submission(application_id: str) -> str:
    return (f"Application {application_id} stays exactly as submitted — I can't modify submitted applications in this sample. "
            "I've started a new quote from your updated details.")


# --------------------------------------------------------------------------- lookups
def status_text(rec: Dict[str, Any]) -> str:
    origin = "synthetic sample record" if rec.get("synthetic_seed") else "created in this system"
    return (
        f"Application {rec['application_id']} was found in the mock system ({origin}):\n"
        f"  • Status  : {rec['status']}\n"
        f"  • Loan    : {inr(rec['loan_amount'])} for {months_text(rec['tenure_months'])} at {pct(rec['annual_rate_pct'])} — EMI {inr(rec['emi'])}\n"
        f"  • Income on record: {inr(rec['monthly_income'])} per month\n"
        f"  • Created : {rec['created_at']}\n"
        f"  {rec.get('status_note', '')}"
    ).rstrip()


def status_not_found(application_id: str, mine: Sequence[str]) -> str:
    extra = f" Applications created in this chat: {', '.join(mine)}." if mine else ""
    return f"I couldn't find an application with ID {application_id} in the mock system. Please check the ID (format LN-100001).{extra}"


def status_invalid(message: str) -> str:
    return f"That doesn't look like a valid application ID ({message}). Please use the format LN-100001."


def policy_text(matches: Sequence[Dict[str, Any]]) -> str:
    top = matches[0]
    shown = [top] + [m for m in matches[1:2] if m["score"] >= 0.8 * top["score"]]
    out = ["From the sample policy sheet:"]
    for m in shown:
        out.append(f"  [{m['id']}] {m['title']}: {m['text']}")
    return "\n".join(out)


def policy_no_match() -> str:
    return ("That isn't covered by the sample policy sheet, so I won't guess. It covers the loan amount and tenure limits, "
            "the minimum income, the EMI limit, the interest-rate card, the EMI formula, how eligibility is decided and "
            "what “submit” does.")


def rate_for_tenure(data: Dict[str, Any]) -> str:
    return (f"For a tenure of {months_text(data['tenure_months'])} the rate is {pct(data['annual_rate_pct'])} p.a. "
            f"(rate card {data['slab_id']}, {data['slab_label']}).")


def service_error(what: str, message: str) -> str:
    return (f"I couldn't complete the {what}: {message}. Your details are saved. "
            "Say “retry” to try again.")


# --------------------------------------------------------------------------- summary
def summary_text(s: SessionState) -> str:
    out = [f"Summary so far (turn {s.turn}):"]
    for slot in SLOT_ORDER:
        out.append(f"  • {SLOT_LABEL[slot].capitalize():<14}: {fmt_slot(slot, s.slots[slot.value])}")
    if s.quote:
        q = s.quote
        stale = " (needs recalculation)" if s.quote_stale else ""
        out.append(f"  • Latest quote : EMI {inr(q.emi)} at {pct(q.annual_rate_pct)} — {_status_word(q.eligible)}{stale}")
    else:
        out.append("  • Latest quote : none yet")
    if s.applications:
        out.append("  • Applications : " + ", ".join(s.applications))
    if s.pending_action:
        out.append("  • Waiting for  : your yes/no to submit")
    return "\n".join(out)


# --------------------------------------------------------------------------- quick replies
def suggestions(s: SessionState) -> List[str]:
    a = s.awaiting
    if a and a.kind == "income_period":
        return ["Monthly", "Yearly"]
    if a and a.kind == "confirm_submit":
        return ["Yes, confirm", "No, cancel", "Make it 4 lakh"]
    if a and a.kind == "slot" and a.slot == Slot.INCOME:
        return ["60000 per month", "12 lakh per year", "What's the minimum income?"]
    if a and a.kind == "slot" and a.slot == Slot.AMOUNT:
        return ["3 lakh", "5 lakh", "10 lakh"]
    if a and a.kind == "slot" and a.slot == Slot.TENURE:
        return ["2 years", "4 years", "60 months"]
    if s.stage == Stage.QUOTED:
        if s.quote and s.quote.eligible:
            return ["Submit", "Make it 8 lakh", "What about 5 years?", "How is EMI calculated?"]
        return ["Make it 8 lakh", "What about 6 years?", "What's the EMI limit?"]
    if s.stage == Stage.SUBMITTED:
        return ["New quote", f"Status of {s.applications[-1] if s.applications else 'LN-100001'}"]
    if s.asked_application_id:
        return ["LN-100001", "LN-100002"]
    return ["I earn 80,000 a month and need 6 lakh for 4 years", "What's the interest rate?", "Help"]
