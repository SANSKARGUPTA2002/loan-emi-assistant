"""Dialogue manager (DM): the policy that decides what the assistant does with each message.

One call to ``DialogueManager.handle`` performs, in order:

    1. NLU           message -> acts + slot entities + flags            (nlu.py)
    2. Guards        reset / unsupported product / out of scope
    3. Confirmation  if a submit is pending: yes -> write, no -> cancel
    4. Slot update   validate each value against the rules, store it, log old -> new
    5. Other acts    policy question, status lookup, summary, help, social
    6. Re-check      anything that depended on a changed slot is recomputed (rate, EMI, eligibility)
    7. Closing       quote + options, a confirmation prompt, or the next question
    8. NLG           blocks are joined into one reply                    (nlg.py)

State lives in ``SessionState``; all back-end work goes through the tool registry, so every number in a reply
can be traced to a tool call.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set

from . import nlg
from .backend.rulebook import RuleBook
from .models import Awaiting, BotReply, Entity, Intent, NLUResult, Quote, RuleCheck, Slot, Stage
from .nlu import MAX_MESSAGE_CHARS, NLUContext, RuleBasedNLU
from .state import SessionState
from .textnum import to_int
from .tools import ToolRegistry, ToolResult

# flags that mean "the user is trying to change a detail" (they withdraw a pending confirmation)
_SLOT_FLAGS = ("ambiguous_numbers", "range_ambiguity", "conflicting_values", "period_answer",
               "change_without_value", "fractional_tenure", "ambiguous_direction", "relative_income",
               "relative_unit_missing")
# flags whose message is already an explanation (so the reply must not also say "I didn't understand")
_EXPLAINED_FLAGS = _SLOT_FLAGS + ("emi_budget", "rate_override")


@dataclass
class _Outcome:
    """Collects what happened while applying the entities of one message."""

    changes: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    error_slots: Set[Slot] = field(default_factory=set)


def _monthly(value: int, period: str) -> int:
    if period == "annual":
        return to_int(Decimal(value) / 12)
    return value


class DialogueManager:
    def __init__(self, tools: ToolRegistry, rulebook: RuleBook, nlu: Optional[RuleBasedNLU] = None) -> None:
        self.tools = tools
        self.rb = rulebook
        self.nlu = nlu or RuleBasedNLU()

    # ================================================================== public entry point
    def handle(self, s: SessionState, text: str) -> BotReply:
        s.turn += 1
        self.tools.begin_turn()
        raw = (text or "").strip()
        nlu_result: Optional[NLUResult] = None
        if not raw:
            blocks = [nlg.empty_input(), self._prompt(s)]
        elif len(raw) > MAX_MESSAGE_CHARS:
            blocks = [nlg.too_long(MAX_MESSAGE_CHARS), self._prompt(s)]
        else:
            ctx = NLUContext(stage=s.stage, awaiting=s.awaiting, slots=dict(s.slots), has_quote=s.quote is not None,
                             awaiting_application_id=s.asked_application_id)
            s.asked_application_id = False  # consumed: it only applies to the very next message
            nlu_result = self.nlu.parse(raw, ctx)
            blocks = self._respond(s, nlu_result)
        reply_text = "\n\n".join(b for b in blocks if b).strip()
        s.log_turn({
            "turn": s.turn,
            "user": raw,
            "acts": [a.value for a in nlu_result.acts] if nlu_result else [],
            "tools": [t.name for t in self.tools.trace],
            "reply": reply_text,
        })
        return BotReply(
            text=reply_text,
            stage=s.stage,
            awaiting=s.awaiting,
            suggestions=nlg.suggestions(s),
            tool_trace=list(self.tools.trace),
            nlu=nlu_result.to_dict() if nlu_result else None,
            state=s.snapshot(),
        )

    # ================================================================== main policy
    def _respond(self, s: SessionState, nlu: NLUResult) -> List[str]:
        acts, flags = set(nlu.acts), nlu.flags

        # ---- 2. guards ---------------------------------------------------------------
        if Intent.RESET in acts:
            self._reset(s)
            return [nlg.reset_text(), self._prompt(s)]
        if Intent.UNSUPPORTED_PRODUCT in acts:
            s.fallback_count = 0
            return [nlg.unsupported_product(flags.get("unsupported_product", "that product"), self.rb), self._prompt(s)]
        if Intent.OUT_OF_SCOPE in acts and not nlu.entities:
            s.fallback_count = 0
            return [nlg.out_of_scope(), self._prompt(s)]

        # ---- 3. pending confirmation ----------------------------------------------------
        if s.stage == Stage.CONFIRMING and s.pending_action and not nlu.entities \
                and not any(flags.get(f) for f in _SLOT_FLAGS):
            # Only explicit consent writes: a bare yes, a plain "submit it", or "retry" after a failed attempt.
            # A question ("is it safe to submit?"), a doubt or a refusal must never reach the write tool.
            retry_ok = Intent.RETRY in acts and int(s.pending_action.get("attempts", 0)) > 0
            consent = Intent.CONFIRM in acts or (Intent.SUBMIT in acts and bool(flags.get("plain_submit"))) or retry_ok
            if consent:
                return self._execute_submit(s)
            if Intent.DENY in acts:
                return self._cancel_pending(s)

        blocks: List[str] = []

        # ---- 4. slot updates ---------------------------------------------------------------
        entities = list(nlu.entities)
        rate_entities: List[Entity] = []
        if (flags.get("rate_question") or flags.get("rate_override")) and not any(e.slot != Slot.TENURE for e in entities):
            rate_entities, entities = entities, []  # "what is the rate for 5 years?" must not change the quote

        if s.awaiting and s.awaiting.kind == "income_period":
            restated = any(e.slot == Slot.INCOME for e in entities)  # e.g. "12 LPA": a new statement supersedes the question
            if flags.get("period_answer") and not restated:
                period = flags["period_answer"]
                pending_value = int(s.awaiting.data["value"])
                entities.insert(0, Entity(Slot.INCOME, _monthly(pending_value, period), f"{pending_value} {period}", period=period))
            if flags.get("period_answer") or restated:
                s.awaiting = None

        # A pending confirmation means "the last thing I asked is yes/no". If the user starts changing anything - even
        # ambiguously - that consent is stale, so withdraw it before the change is processed.
        wants_change = bool(entities) or any(flags.get(f) for f in _SLOT_FLAGS)
        if s.stage == Stage.CONFIRMING and wants_change:
            s.pending_action = None
            s.awaiting = None
            s.stage = Stage.QUOTED
            blocks.append(nlg.confirmation_withdrawn())

        out = _Outcome()
        for entity in entities:
            self._apply_entity(s, entity, out)
        changed: Set[Slot] = {c["slot"] for c in out.changes}
        if s.stage == Stage.NEW and any(v is not None for v in s.slots.values()):
            s.stage = Stage.COLLECTING
        understood = bool(out.changes or out.notes or out.errors or acts - {Intent.UNKNOWN} or any(flags.get(f) for f in _SLOT_FLAGS))
        s.fallback_count = 0 if understood else s.fallback_count

        if changed and s.quote is not None:
            s.quote_stale = True
        new_quote_note = ""
        if changed and s.stage == Stage.SUBMITTED and s.applications:
            new_quote_note = nlg.new_quote_after_submission(s.applications[-1])

        if out.changes:
            blocks.append(nlg.slot_changes(out.changes))
        blocks.extend(out.notes)
        blocks.extend(out.errors)

        # ---- clarifications for things the NLU could not resolve ----------------------------
        asked_followup = False  # True when a clarification already ends with the question the user must answer
        if flags.get("ambiguous_numbers"):
            if flags.get("relative_unit_missing"):
                blocks.append(nlg.relative_unit_missing(flags["ambiguous_numbers"]))
            else:
                blocks.append(nlg.ambiguous_numbers(flags["ambiguous_numbers"]))
        if flags.get("ambiguous_direction"):
            blocks.append(nlg.ambiguous_direction(flags["ambiguous_direction"]))
        if flags.get("relative_income"):
            blocks.append(nlg.relative_income_unsupported())
            asked_followup |= self._await_slot(s, Slot.INCOME.value, change=True)
        if flags.get("rate_override"):
            blocks.append(nlg.rate_override(self.rb))
        if flags.get("range_ambiguity"):
            blocks.append(nlg.range_ambiguity(flags["range_ambiguity"]))
            asked_followup |= self._await_slot(s, flags.get("range_slot"))
        if flags.get("conflicting_values"):
            blocks.append(nlg.conflicting_values(flags["conflicting_values"]))
            asked_followup |= self._await_slot(s, next(iter(flags["conflicting_values"])))
        if flags.get("fractional_tenure"):
            blocks.append(nlg.fractional_tenure(flags["fractional_tenure"]))
        if flags.get("emi_budget"):
            blocks.append(nlg.emi_budget_unsupported())
        if flags.get("change_without_value") and not out.changes:
            target = flags["change_without_value"]
            blocks.append(nlg.change_without_value(target, self.rb))
            asked_followup |= self._await_slot(s, target, change=True)

        # ---- 5. other acts ---------------------------------------------------------------
        if Intent.GREET in acts:
            blocks.insert(0, nlg.greet())
        if Intent.CHECK_STATUS in acts:
            status_blocks, asked_id = self._status(s, flags)
            blocks.extend(status_blocks)
            asked_followup |= asked_id
        if Intent.ASK_POLICY in acts and not flags.get("rate_override"):  # (a custom rate is declined above)
            blocks.extend(self._policy(nlu, rate_entities))
        if Intent.SUMMARY in acts:
            blocks.append(nlg.summary_text(s))
        if Intent.HELP in acts:
            blocks.append(nlg.help_text(self.rb))
        if Intent.THANKS in acts:
            blocks.append(nlg.thanks())
        if Intent.GOODBYE in acts:
            blocks.append(nlg.goodbye())
            return blocks
        if Intent.REQUEST_QUOTE in acts and not nlu.entities and s.stage in (Stage.NEW, Stage.COLLECTING) \
                and not s.slots_complete() and not flags.get("emi_budget"):
            blocks.append(nlg.request_quote_intro())

        # ---- 6./7. re-check dependants and close the turn ---------------------------------------
        pending_period = s.awaiting is not None and s.awaiting.kind == "income_period"
        wants_submit = Intent.SUBMIT in acts or (Intent.CONFIRM in acts and s.stage == Stage.QUOTED and not nlu.entities)
        need_quote = s.slots_complete() and (s.quote is None or s.quote_stale) and not pending_period
        quote_shown = False
        quote_failed = False

        if need_quote:
            previous = s.quote
            quote, error_text = self._build_quote(s, changed)
            if quote is None:
                blocks.append(error_text or "")
                quote_failed = True  # the error text already tells the user how to continue
            else:
                if new_quote_note:
                    blocks.append(new_quote_note)
                if previous is not None and changed:
                    blocks.append(nlg.recheck_note(changed))
                blocks.append(nlg.quote_text(quote, self.rb, previous=previous if changed else None))
                quote_shown = True
        elif Intent.REQUEST_QUOTE in acts and not nlu.entities and s.quote is not None and not s.quote_stale \
                and s.stage == Stage.QUOTED and not wants_submit:
            blocks.append(nlg.quote_text(s.quote, self.rb))
            quote_shown = True

        unknown_only = acts <= {Intent.UNKNOWN} and not entities and not any(flags.get(f) for f in _EXPLAINED_FLAGS)
        if quote_failed:
            pass  # the outage message was the closing prompt; nothing can be submitted until the quote exists
        elif wants_submit and pending_period:
            # an unanswered "per month or per year?" means the details on screen are not final
            blocks.append(nlg.submit_waits_for_income_period())
            blocks.append(self._prompt(s))
        elif wants_submit:
            blocks.extend(self._begin_submit(s))
        elif asked_followup:
            pass  # the clarification already ends with the question the user must answer
        elif quote_shown or (s.quote is not None and not s.quote_stale and s.stage == Stage.QUOTED):
            if unknown_only:  # also after a quote: say plainly that the message was not understood
                s.fallback_count += 1
                blocks.append(nlg.unknown(s.fallback_count))
            if not (Intent.GOODBYE in acts):
                blocks.append(self._prompt(s, skip=out.error_slots))
        else:
            if unknown_only:
                s.fallback_count += 1
                blocks.append(nlg.unknown(s.fallback_count))
            blocks.append(self._prompt(s, skip=out.error_slots))

        if Intent.DENY in acts and not entities and s.stage != Stage.CONFIRMING and len(blocks) == 0:
            blocks.append("Okay.")
        return blocks

    # ================================================================== slot application
    def _apply_entity(self, s: SessionState, e: Entity, out: _Outcome) -> None:
        slot = e.slot
        current = s.slots[slot.value]
        value = e.value

        if slot == Slot.INCOME and e.needs_period:
            threshold = self.rb.income_period_check_above
            if value is not None and value > 12 * self.rb.income_plausible_max:
                pass  # invalid whether it means per month or per year: reject it now instead of asking which
            elif e.assumed_by_question and value is not None and 0 < value < threshold:
                pass  # answer to "what is your monthly income?": the question fixed the unit
            else:
                s.awaiting = Awaiting("income_period", data={"value": int(value or 0)})
                return

        if slot == Slot.TENURE and e.candidates:
            if all(c <= 0 for c in e.candidates):  # "0": not a duration at all, so do not blame the unit
                out.errors.append(nlg.validation_error(self.rb.validate_slot(Slot.TENURE, 0), self.rb, e.raw))
                out.error_slots.add(slot)
                return
            valid = [(i, c) for i, c in enumerate(e.candidates) if self.rb.validate_slot(Slot.TENURE, c) is None]
            if len(valid) == 1:
                idx, value = valid[0]
                out.notes.append(nlg.inferred_tenure(e.raw, value, "years" if idx == 0 else "months", self.rb))
            else:
                out.errors.append(nlg.neither_tenure_valid(e.raw, e.candidates, self.rb))
                out.error_slots.add(slot)
                return

        delta = None
        if e.relative:
            if current is None:
                out.errors.append(nlg.relative_missing(slot))
                out.error_slots.add(slot)
                return
            delta = int(value)
            value = current + delta if e.relative == "add" else current - delta

        issue = self.rb.validate_slot(slot, int(value))
        if issue is not None:
            if delta is not None:
                out.errors.append(nlg.relative_result_invalid(slot, e.relative, delta, int(current), int(value), issue, self.rb))
            else:
                out.errors.append(nlg.validation_error(issue, self.rb, e.raw))
            out.error_slots.add(slot)
            return
        if current == value:
            out.notes.append(nlg.unchanged(slot, int(value)))
            return
        s.slots[slot.value] = int(value)
        s.slot_log.append({"turn": s.turn, "slot": slot.value, "old": current, "new": int(value), "raw": e.raw})
        earlier = next((c for c in out.changes if c["slot"] == slot), None)
        if earlier is not None:  # same slot twice in one message: show one change, first old -> last new
            earlier["new"], earlier["raw"] = int(value), e.raw
            if earlier["old"] == earlier["new"]:
                out.changes.remove(earlier)
        else:
            out.changes.append({"slot": slot, "old": current, "new": int(value), "raw": e.raw})

    # ================================================================== quote
    def _build_quote(self, s: SessionState, changed: Set[Slot]) -> "tuple[Optional[Quote], Optional[str]]":
        income = s.slots[Slot.INCOME.value]
        amount = s.slots[Slot.AMOUNT.value]
        tenure = s.slots[Slot.TENURE.value]
        previous = s.quote

        # the rate depends only on the tenure: reuse it unless the tenure changed
        if previous is not None and previous.tenure_months == tenure and Slot.TENURE not in changed:
            rate = {"annual_rate_pct": previous.annual_rate_pct, "slab_id": previous.slab_id, "slab_label": previous.slab_label}
        else:
            res = self.tools.call("lookup_interest_rate", {"tenure_months": tenure})
            if not res.ok:
                return None, self._failure_text("interest-rate lookup", res)
            rate = res.data

        emi_res = self.tools.call("calculate_emi", {"principal": amount, "annual_rate_pct": rate["annual_rate_pct"], "tenure_months": tenure})
        if not emi_res.ok:
            return None, self._failure_text("EMI calculation", emi_res)
        elig_res = self.tools.call("check_eligibility", {"monthly_income": income, "loan_amount": amount, "tenure_months": tenure})
        if not elig_res.ok:
            return None, self._failure_text("eligibility check", elig_res)

        e, c = emi_res.data, elig_res.data
        if e["emi"] != c["emi"] or rate["annual_rate_pct"] != c["annual_rate_pct"]:
            return None, "Internal consistency check failed between the EMI and eligibility services; I won't show numbers I can't trust. Please say “retry”."

        s.quote_version += 1
        quote = Quote(
            version=s.quote_version, monthly_income=income, loan_amount=amount, tenure_months=tenure,
            annual_rate_pct=rate["annual_rate_pct"], slab_id=rate["slab_id"], slab_label=rate["slab_label"],
            emi=e["emi"], total_payable=e["total_payable"], total_interest=e["total_interest"],
            emi_to_income_pct=c["emi_to_income_pct"], max_emi_allowed=c["max_emi_allowed"], eligible=c["eligible"],
            checks=[RuleCheck(**chk) for chk in c["checks"]],
            max_amount_same_tenure=c.get("max_amount_same_tenure"), min_tenure_same_amount=c.get("min_tenure_same_amount"),
        )
        s.quote, s.quote_stale = quote, False
        s.stage = Stage.QUOTED
        s.awaiting = None
        return quote, None

    def _failure_text(self, what: str, res: ToolResult) -> str:
        return nlg.service_error(what, res.error_message or "unknown error")

    # ================================================================== submit (the write action)
    def _begin_submit(self, s: SessionState) -> List[str]:
        q = s.quote
        if q is None or s.quote_stale or not s.slots_complete():
            return [nlg.cannot_submit_no_quote(), self._prompt(s)]
        if str(q.version) in s.submitted:
            return [nlg.already_submitted(s.submitted[str(q.version)])]
        if not q.eligible:
            return [nlg.cannot_submit_ineligible(q), nlg.quote_options(q)]
        s.stage = Stage.CONFIRMING
        s.pending_action = {"type": "submit_application", "quote_version": q.version, "attempts": 0}
        s.awaiting = Awaiting("confirm_submit")
        return [nlg.confirm_prompt(q)]

    def _execute_submit(self, s: SessionState) -> List[str]:
        q = s.quote
        assert q is not None and s.pending_action is not None
        fingerprint = hashlib.sha1(
            f"{q.monthly_income}|{q.loan_amount}|{q.tenure_months}|{q.annual_rate_pct}|{q.emi}".encode("utf-8")).hexdigest()[:8]
        res = self.tools.call(
            "submit_application",
            {"request_id": f"{s.session_id}:{s.epoch}:{q.version}:{fingerprint}", "monthly_income": q.monthly_income,
             "loan_amount": q.loan_amount, "tenure_months": q.tenure_months},
            confirmed=True,
        )
        if res.ok:
            record = res.data
            if record.get("duplicate"):
                text = nlg.already_submitted(record["application_id"])
            else:
                text = nlg.submit_success(record)
            if record["application_id"] not in s.applications:
                s.applications.append(record["application_id"])
            s.submitted[str(q.version)] = record["application_id"]
            s.stage, s.pending_action, s.awaiting = Stage.SUBMITTED, None, None
            return [text]
        if res.error_code == "service_unavailable":
            s.pending_action["attempts"] = int(s.pending_action.get("attempts", 0)) + 1
            s.stage, s.awaiting = Stage.CONFIRMING, Awaiting("confirm_submit")
            return [nlg.submit_failed(res.error_message or "the service is unavailable")]
        s.stage, s.pending_action, s.awaiting = Stage.QUOTED, None, None
        return [nlg.submit_rejected(res.error_message or "invalid request")]

    def _cancel_pending(self, s: SessionState) -> List[str]:
        s.pending_action = None
        s.awaiting = None
        s.stage = Stage.QUOTED
        return [nlg.cancelled()]

    # ================================================================== read-only lookups
    def _status(self, s: SessionState, flags: Dict[str, Any]) -> "tuple[List[str], bool]":
        """Look up an application. Returns (reply blocks, True if the reply ends by asking for the ID)."""
        app_id = flags.get("application_id")
        if not app_id:
            if s.applications:
                app_id = s.applications[-1]
            else:
                s.asked_application_id = True  # the open slot/confirmation question is left untouched
                return [nlg.ask_application_id()], True
        res = self.tools.call("get_application_status", {"application_id": app_id})
        if res.ok:
            return [nlg.status_text(res.data)], False
        if res.error_code == "record_not_found":
            return [nlg.status_not_found(app_id, s.applications)], False
        if res.error_code == "invalid_request":
            return [nlg.status_invalid(res.error_message or "")], False
        return [self._failure_text("status lookup", res)], False

    def _policy(self, nlu: NLUResult, rate_entities: List[Entity]) -> List[str]:
        blocks: List[str] = []
        if nlu.flags.get("rate_question"):
            months = self._tenure_from(rate_entities)
            if months is not None:
                r = self.tools.call("lookup_interest_rate", {"tenure_months": months})
                if r.ok:
                    blocks.append(nlg.rate_for_tenure(r.data))
        res = self.tools.call("search_policy", {"query": nlu.text})
        if not res.ok:
            blocks.append(self._failure_text("policy lookup", res))
        elif res.data["matches"]:
            blocks.append(nlg.policy_text(res.data["matches"]))
        elif not blocks:
            blocks.append(nlg.policy_no_match())
        return blocks

    def _tenure_from(self, entities: List[Entity]) -> Optional[int]:
        for e in entities:
            if e.slot != Slot.TENURE:
                continue
            if e.candidates:
                valid = [c for c in e.candidates if self.rb.validate_slot(Slot.TENURE, c) is None]
                return valid[0] if len(valid) == 1 else None
            if e.value is not None and self.rb.validate_slot(Slot.TENURE, e.value) is None:
                return e.value
        return None

    # ================================================================== prompts / reset
    def _await_slot(self, s: SessionState, slot_value: Optional[str], change: bool = False) -> bool:
        """Make the next bare reply answer ``slot_value``. Returns True if a slot question is now open."""
        if slot_value not in {sl.value for sl in Slot}:
            return False
        if s.awaiting is not None and s.awaiting.kind == "income_period":
            return False  # an unanswered income-period question takes precedence
        s.awaiting = Awaiting("slot", Slot(slot_value), {"change": True} if change else {})
        if s.stage == Stage.NEW:
            s.stage = Stage.COLLECTING
        return True

    def _prompt(self, s: SessionState, skip: Optional[Set[Slot]] = None) -> str:
        skip = skip or set()
        a = s.awaiting
        if a and a.kind == "income_period":
            return nlg.period_question(int(a.data["value"]))
        if s.stage == Stage.CONFIRMING and s.pending_action:
            s.awaiting = Awaiting("confirm_submit")
            return nlg.confirm_reminder()
        missing = s.missing_slots()
        if missing:
            slot = missing[0]
            if s.stage in (Stage.NEW, Stage.COLLECTING):
                s.stage = Stage.COLLECTING
            s.awaiting = Awaiting("slot", slot)
            return "" if slot in skip else nlg.ask_slot(slot, self.rb)
        s.awaiting = None
        if s.quote is None:
            return "I have all three details but no quote yet. Say “retry” and I'll calculate it."
        if s.stage == Stage.SUBMITTED:
            return "Anything else? Say “new quote” to start another, or “status LN-…” to check an application."
        return nlg.quote_options(s.quote)

    def _reset(self, s: SessionState) -> None:
        s.stage = Stage.NEW
        s.slots = {sl.value: None for sl in Slot}
        s.awaiting = None
        s.quote = None
        s.quote_stale = False
        s.pending_action = None
        s.fallback_count = 0
