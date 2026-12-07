"""Rule-based natural-language understanding (NLU).

Input  : one user message plus a small ``NLUContext`` (stage, what the assistant just asked, filled slots).
Output : ``NLUResult`` = dialogue acts (intents) + slot entities + flags for things the dialogue manager
         must handle (ambiguities, unsupported requests ...).

How a number gets a meaning
    1. ``textnum.find_mentions`` finds every number and its unit.
    2. Durations (``4 years``, ``36 months``) always mean *tenure*.
    3. For each money mention the words around it are scored: ``earn/salary/income`` or a period such as
       ``a month`` / ``per annum`` point to *income*; ``loan/need/borrow/amount`` point to the *loan amount*.
    4. With no cue the number takes the slot the assistant just asked for, otherwise the loan amount.
    5. A small bare number (``5``) that is not a duration is ambiguous and is never guessed.

Why rules and not a trained model: the domain has three slots and a closed intent set, every decision must be
explainable, and money values must be extracted exactly. A learned model (or an LLM behind the same
``parse`` interface) is a Phase II option; see docs/PHASE2_PLAN in the report.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from .models import Awaiting, Entity, Intent, NLUResult, Slot, Stage
from .textnum import Mention, find_mentions, mark_ranges, to_int, words_to_digits

MAX_MESSAGE_CHARS = 500


@dataclass
class NLUContext:
    """What the NLU may know about the conversation (read-only)."""

    stage: Stage = Stage.NEW
    awaiting: Optional[Awaiting] = None
    slots: Dict[str, Optional[int]] = field(default_factory=dict)
    has_quote: bool = False
    awaiting_application_id: bool = False  # the assistant just asked 'which application?'

    @property
    def awaiting_slot(self) -> Optional[Slot]:
        if self.awaiting and self.awaiting.kind == "slot":
            return self.awaiting.slot
        return None


# --------------------------------------------------------------------------- normalisation
def normalize(text: str) -> str:
    t = text.strip().lower()
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r"[–—−]", "-", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\bp\.\s?a\b\.?", "pa", t)  # "p.a." -> "pa" (the full stop would otherwise end the clause)
    t = re.sub(r"\bp\.\s?m\b\.?", "pm", t)
    return words_to_digits(t)


# --------------------------------------------------------------------------- cue lexicons
_CLAUSE_BREAK = re.compile(r"[.;!?,]|\b(?:and|but|while|whereas|though|however|also)\b")

INCOME_CUE = re.compile(
    r"\b(?:earn(?:s|ing|ed)?|earnings?|income|salary|salaried|take[- ]?home|ctc|stipend|wages?|paid|pay\s+(?:is|of))\b"
)
AMOUNT_CUE = re.compile(
    r"\b(?:loans?|borrow(?:ing|ed)?|lend(?:ing)?|need(?:s|ed)?|want(?:s|ed)?|require(?:s|d)?|requirement|"
    r"looking\s+for|amount|principal|financ(?:e|ing)|apply(?:ing)?\s+for|ask(?:ing)?\s+for|take\s+(?:a|an|out)|"
    r"avail|would\s+like|wish|credit\s+of|fund(?:s|ing)?)\b"
)
AMOUNT_RIGHT = re.compile(r"^\s*(?:as\s+)?(?:the\s+|a\s+|my\s+)?(?:personal\s+)?(?:loan|amount|principal|financing)\b")
INCOME_RIGHT = re.compile(r"^\s*(?:as\s+)?(?:my\s+|the\s+)?(?:monthly\s+|annual\s+|yearly\s+)?(?:salary|income|ctc|pay|earnings?)\b")
PERIOD_MONTH = re.compile(
    r"^\s*(?:/\s*(?:month|mo|mth)\b|per\s+(?:month|mth|mo)\b|a\s+month\b|every\s+month\b|each\s+month\b|monthly\b|pm\b|p\.m\.?|mthly\b)"
)
PERIOD_YEAR = re.compile(
    r"^\s*(?:/\s*(?:year|yr|annum)\b|per\s+(?:year|yr|annum|anum)\b|a\s+year\b|every\s+year\b|each\s+year\b|"
    r"yearly\b|annually\b|annual\b|p\.a\.?(?![a-z])|pa\b|lpa\b)"
)
PERIOD_LEFT_MONTH = re.compile(r"\b(?:monthly|per\s+month|mthly)\b")
PERIOD_LEFT_YEAR = re.compile(r"\b(?:annual|yearly|annually|per\s+annum|per\s+year)\b")
PERIOD_ANSWER_MONTH = re.compile(r"\b(?:month|monthly|per\s+month|a\s+month|mthly|pm)\b")
PERIOD_ANSWER_YEAR = re.compile(r"\b(?:year|yearly|annual|annually|annum|per\s+year|a\s+year|pa|lpa|p\.a\.?)\b")

TENURE_CUE = re.compile(r"\b(?:tenure|tenor|term|duration|period|repay(?:ment)?|years?|months?)\b")
EMI_BUDGET_RE = re.compile(
    r"\b(?:afford|can\s+pay|can\s+spend|budget|comfortable|keep)\b[^.?!]{0,30}\bemi\b|"
    r"\bemi\b[^.?!]{0,25}\b(?:budget|under|below|within|less\s+than|not\s+more\s+than|max(?:imum)?|upto|up\s+to|at\s+most|around|capped)\b|"
    r"\bemi\s+budget\b"
)

# A change is *relative* ("by 1 lakh", "+1 lakh", "add 1 lakh", "1 lakh more") rather than a new value ("to 8 lakh").
# The direction comes from the nearest increase/decrease word; if the text says "by N" without any, the user is asked.
ADD_WORD = re.compile(
    r"\b(?:increas\w*|rais\w*|extend\w*|bump\w*|boost\w*|hik\w*|enhanc\w*|grow\w*|stretch\w*|prolong\w*|lengthen\w*|"
    r"push\w*|top\s+up|add\w*|plus|more|extra|longer|higher|bigger|larger|additional|another|up)\b"
)
SUB_WORD = re.compile(
    r"\b(?:reduc\w*|decreas\w*|lower\w*|cut\w*|trim\w*|shorten\w*|drop\w*|minus|less|shav\w*|slash\w*|deduct\w*|"
    r"subtract\w*|knock\w*|remov\w*|fewer|shorter|smaller|decline\w*|down)\b|\btake\w*\s+off\b"
)
# verbs that are deltas by themselves, so "add 1 lakh" / "deduct 1 lakh from the loan" need no "by"
DELTA_VERB_ADJ = re.compile(
    r"\b(?:add\w*|plus|minus|subtract\w*|deduct\w*|take\w*\s+off|knock\w*|slash\w*|trim\w*|shav\w*|top\s+up|remov\w*|cut)\b"
    r"(?:\s+(?:another|an\s+additional|a\s+further|the|my|it|of))*\s*$"
)
REL_RIGHT_ADD = re.compile(r"^\s*(?:more(?!\s+or\s+less)|extra|additional|higher|longer|bigger|larger)\b")
REL_RIGHT_SUB = re.compile(r"^\s*(?:less|lower|shorter|fewer|smaller|off)\b")

# an EMI figure is a monthly payment the user can afford, not an income or a loan amount
EMI_WORD = r"(?:emis?|instal?lments?|monthly\s+(?:payments?|repayments?))"
EMI_LEFT = re.compile(
    r"\b" + EMI_WORD + r"\b(?:\s+(?:of|is|are|be|by|to|at|only|around|about|approx\w*|rs\.?|₹|inr|=|:))*\s*$|"
    r"\b(?:afford|can\s+pay|can\s+spend|can\s+manage|comfortable(?:\s+(?:with|paying))?|budget|"
    + EMI_WORD + r"\s+(?:should\s+(?:not\s+)?(?:be|exceed)|not\s+(?:more\s+than|exceed)|"
    r"(?:up\s*to|upto|max(?:imum)?|under|below|within|at\s+most|capped(?:\s+(?:at|to))?|limit(?:ed)?(?:\s+to)?)))\b"
    r"(?:\s+(?:of|is|are|be|only|around|about|approx\w*|to|at|rs\.?|₹|inr|=|:))*\s*$"
)
# ... and the figure may come first: "15k EMI is my limit", "12000 per month EMI", "14000 is the EMI I can afford"
EMI_RIGHT = re.compile(
    r"^\s*(?:(?:per\s+month|a\s+month|monthly|/\s*month|pm)\s+)?(?:(?:is|as|will\s+be|would\s+be)\s+(?:the|my|an?)\s+)?" + EMI_WORD + r"\b"
)

CORRECTION_CUE = re.compile(
    r"\b(?:instead|actually|change|changed|make\s+it|make\s+that|update|switch|rather|sorry|i\s+meant|no\s+wait|"
    r"what\s+about|how\s+about|what\s+if|let'?s\s+(?:do|try|go)|can\s+we\s+(?:do|make|try|go)|modify|revise|edit|"
    r"adjust|increase|decrease|reduce|raise|lower|extend|shorten|correction|not\s+\d)\b"
)
REPAIR_CUE = re.compile(r"\b(?:no\s+wait|actually|sorry|i\s+mean|i\s+meant|rather|instead|correction|make\s+that|scratch\s+that)\b")
CHANGE_VERB = re.compile(
    r"\b(?:increas\w*|decreas\w*|reduc\w*|rais\w*|lower\w*|extend\w*|shorten\w*|chang\w*|modif\w*|updat\w*|edit\w*|adjust\w*|"
    r"make\s+it|bump\w*|cut\w*|stretch\w*|lengthen\w*|prolong\w*|hik\w*)\b"
)

# --------------------------------------------------------------------------- intent lexicons
GREET_RE = re.compile(r"^(?:hi+|hello+|hey+|hola|namaste|good\s+(?:morning|afternoon|evening)|yo|greetings)\b")
THANKS_RE = re.compile(r"\b(?:thanks|thank\s*you|thx|ty|cheers|appreciate(?:d)?)\b")
BYE_RE = re.compile(r"\b(?:bye|goodbye|see\s+you|that'?s\s+all|that\s+is\s+all|nothing\s+else|quit|exit|done\s+for\s+now|talk\s+later)\b")
HELP_RE = re.compile(
    r"^(?:help|\?+)$|\b(?:what\s+can\s+you\s+do|how\s+does\s+this\s+work|how\s+do\s+i\s+use|what\s+do\s+you\s+do|"
    r"who\s+are\s+you|what\s+are\s+you|menu|commands)\b"
)
RESET_RE = re.compile(
    r"\b(?:start\s+over|start\s+again|restart|reset|new\s+(?:quote|loan|calculation|conversation|query)|begin\s+again|"
    r"from\s+scratch|clear\s+(?:everything|all)|another\s+(?:quote|loan|calculation))\b"
)
SUMMARY_RE = re.compile(
    r"\b(?:summary|summari[sz]e|recap|so\s+far|what\s+have\s+(?:we|you)|what\s+do\s+you\s+have|"
    r"show\s+(?:me\s+)?(?:my\s+)?(?:details|state|quote|summary)|review\s+(?:my\s+)?(?:details|quote))\b"
)
RETRY_RE = re.compile(r"^(?:please\s+)?(?:retry|re-?try|try\s+again|try\s+once\s+more)[\s.!]*$|^again[\s.!]*$")
NEGATION_RE = re.compile(r"\b(?:don'?t|do\s+not|dont|not|never|wait|hold\s+on|hold\s+off|stop|cancel|abort|nope|no)\b")
# words that may appear in a plain "go ahead and submit" - anything else (a question, a doubt) is not consent to a write
PLAIN_SUBMIT_TOKENS = {
    "submit", "it", "please", "pls", "now", "go", "ahead", "and", "apply", "confirm", "confirmed", "do", "yes", "yeah", "yep",
    "ok", "okay", "that", "the", "application", "this", "sure", "proceed", "then", "just", "i", "want", "to", "would", "like",
    "wish", "kindly", "for", "me", "my", "loan", "quote", "with", "these", "details", "book", "finalize", "finalise", "file",
    "send", "place", "raise", "can", "you",
}
SUBMIT_RE = re.compile(
    r"\b(?:submit|apply\s+now|apply\s+for\s+(?:this|it|the\s+loan)|(?:want|would\s+like|wish)\s+to\s+apply|"
    r"go\s+ahead\s+and\s+apply|proceed\s+with\s+(?:the\s+)?(?:application|loan)|send\s+(?:the\s+|my\s+)?application|"
    r"file\s+(?:the\s+|my\s+)?application|finali[sz]e|place\s+(?:the\s+)?application|raise\s+(?:the\s+)?application|"
    r"book\s+it)\b|^apply\b|\bcan\s+i\s+apply\b"
)
HOW_TO_APPLY_RE = re.compile(r"^(?:how|what|where|when|why|which)\b.*\b(?:apply|submit|application)\b")
STATUS_WORD = re.compile(r"\b(?:status|track(?:ing)?|progress|check|where\s+is|update\s+on)\b")
STATUS_STRONG = re.compile(r"\b(?:status|track(?:ing)?|progress|any\s+update|updates?\s+on|where\s+is\s+my)\b")
APPROVAL_RE = re.compile(r"\b(?:approved|approval)\b")
MY_APPLICATION_RE = re.compile(r"^(?:show\s+|see\s+|view\s+)?(?:me\s+)?(?:my|the)\s+application\s*[?!.]*$")
APPLICATION_WORD = re.compile(r"\b(?:application|app|request|reference|ref|id)\b")
QUESTION_RE = re.compile(
    r"\?\s*$|^(?:what|whats|what's|how|why|which|who|when|where|is|are|does|do|can|could|tell\s+me|explain|give\s+me|show\s+me|any)\b|"
    r"\b(?:want\s+to\s+know|wondering|curious|let\s+me\s+know)\b"
)
POLICY_TOPIC_RE = re.compile(
    r"\b(?:interest|rates?|roi|minimum|maximum|min|max|limits?|cap|criteria|rules?|polic(?:y|ies)|requirements?|"
    r"formula|documents?|paperwork|kyc|charges|fees?|processing|foir|slab|credit\s+score|cibil|"
    r"how\s+(?:is|are|do|does)\s+(?:the\s+)?(?:emi|interest|eligibility)|how\s+(?:do|can|to)\s+(?:i\s+)?(?:apply|submit)|"
    r"what\s+is\s+(?:an?\s+)?(?:emi|foir)|what\s+happens\s+(?:when|after)|what\s+does\s+submit)\b"
)
RATE_Q_RE = re.compile(r"\b(?:interest|rate|rates|roi)\b")
QUOTE_WORD_RE = re.compile(r"\b(?:emi|quote|eligib\w*|qualif\w*|calculate|compute|afford)\b")
UNSUPPORTED_PRODUCT_RE = re.compile(
    r"\b(?:home|housing|house|mortgage|property|car|auto|vehicle|bike|two[- ]wheeler|education|student|study|gold|"
    r"business|mudra|agri\w*|overdraft|payday)\s+(?:loan|loans|finance)\b|\b(?:mortgage|credit\s+card|overdraft|loan\s+against)\b"
)
OUT_OF_SCOPE_RE = re.compile(
    r"\b(?:weather|joke|news|stocks?|share\s+market|sensex|nifty|crypto|bitcoin|recipe|movie|cricket|football|"
    r"capital\s+of|translate|poem|song|horoscope|lottery|account\s+balance|balance|block\s+(?:my\s+)?card|"
    r"insurance|mutual\s+funds?|sip|invest(?:ment|ing)?|tax|itr|fixed\s+deposit|passbook|cheque|upi|netbanking|"
    r"password|branch|atm|complaint|customer\s+care|human|agent|credit\s+score|cibil)\b"
)
LOAN_WORD_RE = re.compile(
    r"\b(?:loan|borrow|emi|eligib\w*|qualif\w*|quote|installment|instalment|pre-?approv\w*|finance|payable|"
    r"total\s+(?:amount|interest|cost|repayment)|how\s+much\s+(?:will|do|would)\s+i\s+pay)\b"
)

YES_WORDS = {"yes", "yep", "yeah", "yup", "y", "sure", "ok", "okay", "confirm", "confirmed", "correct", "right",
             "affirmative", "absolutely", "definitely", "proceed", "fine", "agreed", "alright"}
YES_FILLER = {"please", "do", "it", "go", "ahead", "that", "is", "thats", "that's", "looks", "good", "sounds", "submit",
              "apply", "now", "thanks", "thank", "you", "the", "application", "this", "one", "with", "these", "details",
              "and", "i", "want", "to", "its", "it's", "all", "again", "try"}
NO_WORDS = {"no", "nope", "nah", "n", "cancel", "stop", "negative", "abort"}
NO_PHRASE = re.compile(r"^(?:never\s+mind|not\s+now|not\s+yet|don'?t\s+(?:submit|apply|do|proceed)|do\s+not\s+(?:submit|apply|proceed)|no\s+thanks)\b")


def _intval(d: Decimal) -> int:
    return to_int(d)


def _change_target(t: str) -> Optional[Slot]:
    """Which slot a value-less change request ("make it longer", "raise my income") is about."""
    if re.search(r"\b(?:tenure|tenor|term|duration|repayment|period)\b", t):
        return Slot.TENURE
    if re.search(r"\b(?:income|salary|earnings?|ctc|stipend|wages?)\b", t):
        return Slot.INCOME
    if re.search(r"\b(?:amount|loan|principal)\b", t):
        return Slot.AMOUNT
    if re.search(r"\b(?:longer|shorter)\b", t):
        return Slot.TENURE
    if re.search(r"(?<!per )(?<!a )(?<!every )(?<!each )\b(?:years?|months?)\b", t):
        return Slot.TENURE
    return None


class RuleBasedNLU:
    """Deterministic NLU. ``parse`` is the only public method (the interface an LLM-based NLU would also implement)."""

    # ------------------------------------------------------------------ windows
    @staticmethod
    def _left(text: str, mentions: List[Mention], idx: int) -> str:
        lower = mentions[idx - 1].end if idx > 0 else 0
        seg = text[lower:mentions[idx].start]
        last = None
        for br in _CLAUSE_BREAK.finditer(seg):
            last = br
        if last:
            seg = seg[last.end():]
        return seg[-45:]

    @staticmethod
    def _right(text: str, mentions: List[Mention], idx: int) -> str:
        upper = mentions[idx + 1].start if idx + 1 < len(mentions) else len(text)
        seg = text[mentions[idx].end:upper]
        br = _CLAUSE_BREAK.search(seg)
        if br:
            seg = seg[:br.start()]
        return seg[:32]

    # ------------------------------------------------------------------ role scoring
    @staticmethod
    def _score_money(left: str, right: str, m: Mention) -> Tuple[int, int, Optional[str]]:
        inc = amt = 0
        period = m.period_hint
        li = [x.end() for x in INCOME_CUE.finditer(left)]
        la = [x.end() for x in AMOUNT_CUE.finditer(left)]
        if li and la:  # both present: the cue nearest to the number wins
            if max(li) > max(la):
                inc += 3
                amt += 1
            else:
                amt += 3
                inc += 1
        elif li:
            inc += 3
        elif la:
            amt += 3
        if AMOUNT_RIGHT.match(right):
            amt += 2
        if INCOME_RIGHT.match(right):
            inc += 2
        if PERIOD_MONTH.match(right):
            inc += 4
            period = "monthly"
        elif PERIOD_YEAR.match(right):
            inc += 4
            period = "annual"
        if m.unit == "lpa":
            inc += 5
            period = "annual"
        if inc and period is None:
            if PERIOD_LEFT_MONTH.search(left):
                period = "monthly"
            elif PERIOD_LEFT_YEAR.search(left):
                period = "annual"
        return inc, amt, period

    @staticmethod
    def _relative(left: str, right: str, has_quote: bool) -> Tuple[Optional[str], bool]:
        """Is this number a *change by* rather than a new value? Returns (direction, direction_unknown).

        direction is "add" / "sub" / None (None = an absolute value). direction_unknown is True for "by 1 lakh" with no
        increase/decrease word while a quote exists: the number must not be taken as an absolute value, so the user is asked.
        """
        l = left.rstrip()
        by = bool(re.search(r"\bby$", l))
        plus = bool(re.search(r"(?:^|\s)\+$", l))
        adjacent = bool(DELTA_VERB_ADJ.search(left))
        right_add, right_sub = bool(REL_RIGHT_ADD.match(right)), bool(REL_RIGHT_SUB.match(right))
        if not (by or plus or adjacent or right_add or right_sub):
            return None, False
        add_end = max((m.end() for m in ADD_WORD.finditer(left)), default=-1)
        sub_end = max((m.end() for m in SUB_WORD.finditer(left)), default=-1)
        if plus or add_end > sub_end:
            return "add", False
        if sub_end > add_end:
            return "sub", False
        if right_add:
            return "add", False
        if right_sub:
            return "sub", False
        return None, bool(by and has_quote)

    def _range_slot(self, t: str, mentions: List[Mention], pair: Tuple[Mention, Mention], ctx: NLUContext) -> str:
        """Which slot a range such as 'between 5 and 7 lakh' is about (so the follow-up question targets it)."""
        a, b = pair
        if a.kind == "duration" or b.kind == "duration":
            return Slot.TENURE.value
        left = self._left(t, mentions, mentions.index(a))
        right = self._right(t, mentions, mentions.index(b))
        inc, amt, _ = self._score_money(left, right, b)
        if inc > amt:
            return Slot.INCOME.value
        if amt > inc:
            return Slot.AMOUNT.value
        if ctx.awaiting_slot in (Slot.INCOME, Slot.AMOUNT):
            return ctx.awaiting_slot.value
        return Slot.AMOUNT.value

    # ------------------------------------------------------------------ main entry point
    def parse(self, text: str, ctx: Optional[NLUContext] = None) -> NLUResult:
        ctx = ctx or NLUContext()
        t = normalize(text)
        flags: Dict[str, Any] = {}
        mentions = find_mentions(t)

        ranges = mark_ranges(t, mentions)
        if ranges:
            flags["range_ambiguity"] = [[a.raw, b.raw] for a, b in ranges]
            flags["range_slot"] = self._range_slot(t, mentions, ranges[0], ctx)

        # ---- application IDs
        for m in mentions:
            if m.kind == "app_id":
                flags["application_id"] = f"LN-{int(m.value)}"
        if ctx.awaiting_application_id and "application_id" not in flags:
            for m in mentions:
                if m.kind == "bare" and re.fullmatch(r"\d{6}", m.raw):
                    flags["application_id"] = f"LN-{int(m.value)}"
                    m.in_range = True  # consume so it is not read as money

        # ---- percentages (a user-supplied rate) / EMI budget
        if any(m.kind == "percent" for m in mentions):
            flags["rate_override"] = True  # rates come only from the rate card, whatever the phrasing
        emi_budget = bool(EMI_BUDGET_RE.search(t))
        if emi_budget:
            flags["emi_budget"] = True

        entities: List[Entity] = []
        ambiguous: List[str] = []
        awaiting_slot = ctx.awaiting_slot

        usable = [(i, m) for i, m in enumerate(mentions) if m.kind in ("money", "bare", "duration") and not m.in_range]
        emi_idx = None
        if emi_budget:  # the money mention nearest the word "emi" is a budget, not income/amount
            emi_pos = t.find("emi")
            money_idx = [(abs(m.start - emi_pos), i) for i, m in usable if m.kind in ("money", "bare") and m.money_like]
            if money_idx:
                emi_idx = min(money_idx)[1]

        for i, m in usable:
            left, right = self._left(t, mentions, i), self._right(t, mentions, i)
            rel, direction_unknown = self._relative(left, right, ctx.has_quote)

            # ---------------- durations -> tenure
            if m.kind == "duration":
                if m.value != m.value.to_integral_value():
                    flags["fractional_tenure"] = m.raw
                    continue
                if direction_unknown:
                    flags.setdefault("ambiguous_direction", []).append({"slot": Slot.TENURE.value, "raw": m.raw})
                    continue
                value = -_intval(m.value) if m.negative else _intval(m.value)
                entities.append(Entity(Slot.TENURE, value, m.raw, relative=rel))
                continue

            if i == emi_idx:
                continue

            # ---------------- an EMI / affordability figure is not an income or a loan amount
            plain_unit = m.unit in (None, "k", "thousand")
            if (EMI_LEFT.search(left) or EMI_RIGHT.match(right)) and plain_unit and not AMOUNT_RIGHT.match(right) \
                    and (m.value <= 100000 or PERIOD_MONTH.match(right)):
                flags["emi_budget"] = True
                continue

            # ---------------- small bare numbers (no unit, not money-like)
            if m.kind == "bare" and not m.money_like:
                n = _intval(m.value)
                if m.value != m.value.to_integral_value():
                    ambiguous.append(m.raw)
                    continue
                slot_hint = None
                if TENURE_CUE.search(left):
                    slot_hint = Slot.TENURE
                elif awaiting_slot == Slot.TENURE and not (INCOME_CUE.search(left) or AMOUNT_CUE.search(left)):
                    slot_hint = Slot.TENURE
                if rel is not None or direction_unknown:
                    # "extend the tenure by 2": by 2 months or 2 years? never guess a unit for a change
                    ambiguous.append(m.raw)
                    flags["relative_unit_missing"] = True
                elif slot_hint == Slot.TENURE:
                    entities.append(Entity(Slot.TENURE, None, m.raw, candidates=[n * 12, n],
                                           source="awaiting" if awaiting_slot == Slot.TENURE else "explicit"))
                else:
                    ambiguous.append(m.raw)
                continue

            # ---------------- money (explicit unit/currency or a large bare number)
            inc, amt, period = self._score_money(left, right, m)
            value = -_intval(m.value) if m.negative else _intval(m.value)
            source = "explicit"
            assumed = False
            if inc > amt:
                slot = Slot.INCOME
            elif amt > inc:
                slot = Slot.AMOUNT
            elif awaiting_slot in (Slot.INCOME, Slot.AMOUNT):
                slot, source, assumed = awaiting_slot, "awaiting", True
            elif ctx.awaiting and ctx.awaiting.kind == "income_period" and not ctx.has_quote and not CORRECTION_CUE.search(t):
                # while still collecting details, a bare new figure under an open "per month or per year?" restates the income;
                # once a quote exists an unlabelled figure keeps meaning the loan amount ("make it 8 lakh")
                slot, source = Slot.INCOME, "awaiting"
            else:
                slot, source = Slot.AMOUNT, "default"

            if direction_unknown and slot != Slot.INCOME:
                flags.setdefault("ambiguous_direction", []).append({"slot": slot.value, "raw": m.raw})
                continue
            if slot == Slot.INCOME:
                if rel or direction_unknown:
                    flags["relative_income"] = True
                    continue
                if period == "monthly":
                    entities.append(Entity(Slot.INCOME, value, m.raw, period="monthly", source=source))
                elif period == "annual":
                    entities.append(Entity(Slot.INCOME, _intval(Decimal(value) / 12), m.raw, period="annual", source=source))
                else:
                    entities.append(Entity(Slot.INCOME, value, m.raw, needs_period=True,
                                           assumed_by_question=assumed, source=source))
            else:
                entities.append(Entity(Slot.AMOUNT, value, m.raw, relative=rel, source=source))

        # ---- awaiting an income period: "monthly", "per year" ...
        if ctx.awaiting and ctx.awaiting.kind == "income_period":
            if PERIOD_ANSWER_YEAR.search(t) and not PERIOD_ANSWER_MONTH.search(t):
                flags["period_answer"] = "annual"
            elif PERIOD_ANSWER_MONTH.search(t):
                flags["period_answer"] = "monthly"

        entities = self._resolve_conflicts(t, entities, flags)

        if ambiguous:
            flags["ambiguous_numbers"] = ambiguous

        acts = self._intents(t, ctx, entities, flags)
        # a change request such as "make it longer" that carries no value
        if not entities and not ambiguous and CHANGE_VERB.search(t) and not (set(acts) & {Intent.ASK_POLICY}) \
                and not flags.get("ambiguous_direction") and not flags.get("relative_income"):
            target = _change_target(t)
            if target is not None or re.search(r"\bmake\s+it\b", t):
                flags["change_without_value"] = target.value if target else "unknown"
                acts = [a for a in acts if a != Intent.UNKNOWN]
                acts.append(Intent.CORRECT)
        return NLUResult(text=text, acts=acts, entities=entities, flags=flags)

    # ------------------------------------------------------------------ conflicts within one message
    @staticmethod
    def _resolve_conflicts(t: str, entities: List[Entity], flags: Dict[str, Any]) -> List[Entity]:
        by_slot: Dict[Slot, List[Entity]] = {}
        for e in entities:
            by_slot.setdefault(e.slot, []).append(e)
        keep: List[Entity] = []
        for slot, group in by_slot.items():
            distinct = {(e.value, tuple(e.candidates), e.relative) for e in group}
            if len(group) == 1 or len(distinct) == 1:
                keep.append(group[-1])
            elif REPAIR_CUE.search(t):
                keep.append(group[-1])  # "5 lakh, no wait, 6 lakh" -> the last one wins
            else:
                flags.setdefault("conflicting_values", {})[slot.value] = [e.raw for e in group]
        order = {id(e): n for n, e in enumerate(entities)}
        keep.sort(key=lambda e: order[id(e)])
        return keep

    # ------------------------------------------------------------------ intents
    def _intents(self, t: str, ctx: NLUContext, entities: List[Entity], flags: Dict[str, Any]) -> List[Intent]:
        acts: List[Intent] = []

        def add(intent: Intent) -> None:
            if intent not in acts:
                acts.append(intent)

        stripped = re.sub(r"[^a-z' ]", " ", t).split()

        if RESET_RE.search(t):
            add(Intent.RESET)
        status_like = bool(STATUS_STRONG.search(t)) or (
            bool(APPROVAL_RE.search(t)) and bool(re.search(r"\b(?:my|the)\s+(?:loan|application|request)\b|^(?:is|has|was)\b", t)))
        if "application_id" in flags or MY_APPLICATION_RE.match(t) or (
                not SUBMIT_RE.search(t) and (
                    (STATUS_WORD.search(t) and APPLICATION_WORD.search(t))
                    or (status_like and (APPLICATION_WORD.search(t) or re.search(r"\b(?:loan|it|this)\b", t) or len(stripped) <= 3)))):
            add(Intent.CHECK_STATUS)

        # confirmation / denial (only for short replies; entities mean a correction instead)
        if not entities and stripped:
            if stripped[0] in YES_WORDS and all(w in YES_WORDS or w in YES_FILLER for w in stripped):
                add(Intent.CONFIRM)
            elif re.match(r"^(?:go ahead|do it|sounds good|looks good|that'?s right|that is right)\b", t) and all(
                    w in YES_WORDS or w in YES_FILLER for w in stripped):
                add(Intent.CONFIRM)
        if stripped and not entities and (stripped[0] in NO_WORDS or NO_PHRASE.match(t)):
            add(Intent.DENY)  # "no, make it 7 lakh" is a correction, not a refusal
        if RETRY_RE.match(t):
            add(Intent.RETRY)

        is_question = bool(QUESTION_RE.search(t))
        policy_topic = bool(POLICY_TOPIC_RE.search(t))
        how_to_apply = bool(HOW_TO_APPLY_RE.match(t))

        if SUBMIT_RE.search(t) and not how_to_apply and Intent.CHECK_STATUS not in acts:
            if NEGATION_RE.search(t) and not entities:
                add(Intent.DENY)  # "wait, don't submit" / "I don't want to submit" is a refusal, never a submission
            else:
                add(Intent.SUBMIT)
                # only a plain imperative ("submit it", "go ahead and apply") may confirm a pending write; a question
                # ("is it safe to submit?") or a doubt must not
                flags["plain_submit"] = ("?" not in t) and all(tok in PLAIN_SUBMIT_TOKENS for tok in stripped)
        product = UNSUPPORTED_PRODUCT_RE.search(t)
        if product and not re.search(r"\bpersonal\s+loan\b", t):
            add(Intent.UNSUPPORTED_PRODUCT)
            flags["unsupported_product"] = product.group(0)
        if is_question and policy_topic and not (Intent.UNSUPPORTED_PRODUCT in acts):
            add(Intent.ASK_POLICY)
            if RATE_Q_RE.search(t) and not QUOTE_WORD_RE.search(t):
                flags["rate_question"] = True
        elif RATE_Q_RE.search(t) and not QUOTE_WORD_RE.search(t) and not CHANGE_VERB.search(t) \
                and not flags.get("rate_override") and not re.search(r"\b(?:i|we)\s+(?:want|need)\b", t) \
                and Intent.UNSUPPORTED_PRODUCT not in acts:
            add(Intent.ASK_POLICY)  # "interest rate for 84 months" is a lookup even without a question mark
            flags["rate_question"] = True
        if OUT_OF_SCOPE_RE.search(t) and not (set(acts) & {Intent.ASK_POLICY, Intent.UNSUPPORTED_PRODUCT, Intent.CHECK_STATUS}) \
                and not entities and not LOAN_WORD_RE.search(t):
            add(Intent.OUT_OF_SCOPE)
        if SUMMARY_RE.search(t):
            add(Intent.SUMMARY)
        if HELP_RE.search(t):
            add(Intent.HELP)

        # a lone tenure in a rate question ("rate for 5 years?") is a query parameter, not a change to the quote
        rate_only = (flags.get("rate_question") or flags.get("rate_override")) and not any(e.slot != Slot.TENURE for e in entities)
        if (entities or flags.get("ambiguous_numbers") or flags.get("range_ambiguity") or flags.get("conflicting_values")
                or flags.get("period_answer") or flags.get("ambiguous_direction") or flags.get("relative_income")) \
                and not rate_only and Intent.OUT_OF_SCOPE not in acts:
            prior = any(ctx.slots.get(e.slot.value) is not None for e in entities)
            if prior or CORRECTION_CUE.search(t) or ctx.stage in (Stage.QUOTED, Stage.CONFIRMING, Stage.SUBMITTED):
                add(Intent.CORRECT)
            else:
                add(Intent.PROVIDE_DETAILS)
        if LOAN_WORD_RE.search(t) and not (set(acts) & {Intent.ASK_POLICY, Intent.UNSUPPORTED_PRODUCT, Intent.CHECK_STATUS,
                                                        Intent.SUBMIT, Intent.CORRECT, Intent.PROVIDE_DETAILS, Intent.SUMMARY}):
            add(Intent.REQUEST_QUOTE)
        if GREET_RE.match(t):
            add(Intent.GREET)
        if THANKS_RE.search(t):
            add(Intent.THANKS)
        if BYE_RE.search(t):
            add(Intent.GOODBYE)
        # requests that are understood but unsupported are surfaced through flags (emi_budget, rate_override,
        # fractional_tenure); they still belong to the quote conversation
        if not acts and (flags.get("emi_budget") or flags.get("rate_override") or flags.get("fractional_tenure")):
            add(Intent.REQUEST_QUOTE)
        if not acts:
            add(Intent.UNKNOWN)
        return acts
