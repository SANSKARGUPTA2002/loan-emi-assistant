"""Number, money and duration parsing for the NLU (standard library only).

What it understands
    "6 lakh", "₹5,00,000", "50k", "1.2 crore", "12 LPA", "rs 80000", "five lakh",
    "one and a half lakh", "half a lakh"                       -> money
    "4 years", "36 months", "3-year", "5y", "2 years 6 months" -> durations
    "11.5%"                                                    -> percent
    "LN-100004"                                                -> application ID
    "5-7 lakh", "3 to 5 years", "50k or 60k"                   -> ranges (flagged ambiguous)

The module only *finds and normalises* numbers. Deciding whether a number is
the income, the loan amount or the tenure is the job of ``nlu.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import List, Optional, Tuple

# --------------------------------------------------------------------------- spelled-out numbers
_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUMBER_WORDS = set(_UNITS) | set(_TENS) | {"hundred"}
# a spelled-out number is only converted when one of these follows it ("ten lakh", "three years")
_SCALE_AFTER = {
    "lakh", "lakhs", "lac", "lacs", "lak", "crore", "crores", "thousand", "hundred",
    "year", "years", "yr", "yrs", "month", "months", "mo", "mos", "k",
}


def _parse_number_words(words: List[str]) -> Tuple[Optional[int], int]:
    """Greedy parse of 'two hundred fifty', 'twenty five', 'twelve' ... -> (value, words consumed)."""
    i, total = 0, 0
    if len(words) >= 2 and words[0] in _UNITS and 1 <= _UNITS[words[0]] <= 9 and words[1] == "hundred":
        total, i = _UNITS[words[0]] * 100, 2
    elif words and words[0] == "hundred":
        total, i = 100, 1
    if i < len(words) and words[i] in _TENS:
        total += _TENS[words[i]]
        i += 1
        if i < len(words) and words[i] in _UNITS and 1 <= _UNITS[words[i]] <= 9:
            total += _UNITS[words[i]]
            i += 1
    elif i < len(words) and words[i] in _UNITS:
        total += _UNITS[words[i]]
        i += 1
    return (total, i) if i else (None, 0)


def words_to_digits(text: str) -> str:
    """Replace spelled-out numbers that are followed by a unit with digits ('ten lakh' -> '10 lakh')."""
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text)  # twenty-five -> twenty five
    # "one point five lakh" / "2 point 5 lakh" -> 1.5 / 2.5 (digit words after "point" are read one by one)
    digit_words = "zero|one|two|three|four|five|six|seven|eight|nine"
    text = re.sub(
        rf"\b({digit_words})\s+point\s+((?:{digit_words})(?:\s+(?:{digit_words}))*)\b",
        lambda m: f"{_UNITS[m.group(1)]}." + "".join(str(_UNITS[w]) for w in m.group(2).split()),
        text,
    )
    text = re.sub(r"\b(\d+)\s+point\s+(\d+)\b", r"\1.\2", text)
    # "one and a half" / "2 and a half" -> x.5 ; "half a lakh" -> 0.5 lakh ; "a lakh" -> 1 lakh
    for word, value in _UNITS.items():
        if 1 <= value <= 20:
            text = re.sub(rf"\b{word}\s+and\s+(?:a\s+)?half\b", f"{value}.5", text)
    text = re.sub(r"\b(\d+)\s+and\s+(?:a\s+)?half\b", lambda m: f"{m.group(1)}.5", text)
    text = re.sub(
        r"\bhalf\s+(?:an?\s+)?(lakh|lakhs|lac|lacs|crore|crores|thousand|year|years)\b", r"0.5 \1", text
    )
    text = re.sub(r"\b(?:a|an)\s+(?=(?:lakh|lakhs|lac|lacs|crore|crores|thousand)\b)", "1 ", text)

    tokens = re.findall(r"[a-z]+|[^a-z]+", text)
    out: List[str] = []
    i = 0
    while i < len(tokens):
        if tokens[i] in _NUMBER_WORDS:
            # collect consecutive number words separated only by single spaces
            seq_idx = [i]
            j = i + 1
            while j + 1 < len(tokens) and tokens[j] == " " and tokens[j + 1] in _NUMBER_WORDS:
                seq_idx.append(j + 1)
                j += 2
            value, used = _parse_number_words([tokens[k] for k in seq_idx])
            if value is not None:
                end = seq_idx[used - 1] + 1
                nxt = end + 1 if end < len(tokens) and tokens[end].isspace() else end
                if nxt < len(tokens) and tokens[nxt] in _SCALE_AFTER:
                    out.append(str(value))
                    i = end
                    continue
        out.append(tokens[i])
        i += 1
    return "".join(out)


# --------------------------------------------------------------------------- mentions
NUM = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?"
_MONEY_UNIT_PATTERN = r"crores?|crs?|cr|lakhs?|lacs?|laks?|lak|lpa|thousand|million|mn|k|l"
MULTIPLIER = {
    "k": Decimal(1000), "thousand": Decimal(1000),
    "l": Decimal(100000), "lakh": Decimal(100000), "lakhs": Decimal(100000), "lac": Decimal(100000),
    "lacs": Decimal(100000), "lak": Decimal(100000), "laks": Decimal(100000), "lpa": Decimal(100000),
    "cr": Decimal(10000000), "crs": Decimal(10000000), "crore": Decimal(10000000), "crores": Decimal(10000000),
    "million": Decimal(1000000), "mn": Decimal(1000000),
}

APPID_RE = re.compile(r"\bln[-\s]?(\d{6})\b")
PCT_RE = re.compile(rf"(?P<num>{NUM})\s*(?:%|percent\b|per\s?cent\b|pc\b)")
DUR_RE = re.compile(
    rf"(?P<num>{NUM})\s*-?\s*(?:(?P<unit>years?|yrs?|yr|months?|mos?|mths?|mth|mo)(?![a-z])|(?<=\d)(?P<u1>[ym])(?![a-z]))"
)
MONEY_RE = re.compile(
    rf"(?P<cur1>₹|\brs\.?|\binr\b)?\s*(?P<num>{NUM})(?:\s*(?P<unit>{_MONEY_UNIT_PATTERN})(?![a-z]))?"
    r"(?P<cur2>\s*(?:/-|\brs\b\.?|\brupees?\b|\binr\b))?"
)
RANGE_SEP = re.compile(r"^\s*(?:-|to|or)\s*$")
BETWEEN_AND = re.compile(r"^\s*and\s*$")


@dataclass
class Mention:
    kind: str  # "money" | "duration" | "bare" | "percent" | "app_id"
    start: int
    end: int
    raw: str
    value: Decimal  # rupees for money/bare, months for duration, percent for percent
    unit: Optional[str] = None
    currency: bool = False
    negative: bool = False
    period_hint: Optional[str] = None  # "annual" for LPA
    in_range: bool = False

    @property
    def money_like(self) -> bool:
        """A bare number is 'money-like' when it is written like an amount (>= 1000 or comma-grouped)."""
        return self.kind == "money" or (self.kind == "bare" and (self.value >= 1000 or "," in self.raw))


def _to_decimal(num: str) -> Decimal:
    return Decimal(num.replace(",", ""))


def to_int(d: Decimal) -> int:
    """Round half-up to a whole number. Unlike ``Decimal.quantize`` this never raises for very large values."""
    return int(d.to_integral_value(rounding=ROUND_HALF_UP))


def _minus_pos(text: str, num_start: int) -> Optional[int]:
    """Index of a minus sign that negates the number starting at ``num_start`` ('-5' or '- 5'), else None.

    A dash between two numbers ('5-7 lakh') is a range separator, not a minus sign.
    """
    m = re.search(r"(?:^|[\s(:=,])(-)\s*$", text[:num_start])
    return m.start(1) if m else None


def find_mentions(text: str) -> List[Mention]:
    """Locate every number-like mention in (already normalised, lower-case) ``text``."""
    taken = [False] * len(text)
    found: List[Mention] = []

    def free(s: int, e: int) -> bool:
        return not any(taken[s:e])

    def take(s: int, e: int) -> None:
        for k in range(s, e):
            taken[k] = True

    for m in APPID_RE.finditer(text):
        take(m.start(), m.end())
        found.append(Mention("app_id", m.start(), m.end(), m.group(0), Decimal(m.group(1))))

    for m in PCT_RE.finditer(text):
        if free(m.start(), m.end()):
            take(m.start(), m.end())
            found.append(Mention("percent", m.start(), m.end(), m.group(0), _to_decimal(m.group("num"))))

    for m in DUR_RE.finditer(text):
        if not free(m.start(), m.end()):
            continue
        unit = (m.group("unit") or m.group("u1") or "").lower()
        months_per_unit = 12 if unit.startswith("y") else 1
        value = _to_decimal(m.group("num")) * months_per_unit
        minus = _minus_pos(text, m.start("num"))
        negative = minus is not None
        start = minus if negative else m.start()  # keep the minus sign in the matched text
        take(start, m.end())
        found.append(Mention("duration", start, m.end(), text[start:m.end()], value,
                             unit="years" if months_per_unit == 12 else "months", negative=negative))

    for m in MONEY_RE.finditer(text):
        s, e = m.start(), m.end()
        unit = m.group("unit")
        if unit == "l" and re.search(r"\s", text[m.end("num"):m.start("unit")]):
            unit = None  # a detached 'l' is not 'lakh'
            e = m.end("num")
        if not free(s, e):
            continue
        # drop currency tokens/space that are not really adjacent to the number
        value = _to_decimal(m.group("num"))
        period = None
        if unit:
            value *= MULTIPLIER[unit]
            period = "annual" if unit == "lpa" else None
        currency = bool(m.group("cur1") or m.group("cur2"))
        kind = "money" if (unit or currency) else "bare"
        minus = _minus_pos(text, m.start("num"))
        negative = minus is not None
        start = m.start("num") if not m.group("cur1") else s
        if negative and not m.group("cur1"):
            start = minus  # keep the minus sign in the matched text
        take(start, e)
        found.append(Mention(kind, start, e, text[start:e].strip(), value, unit=unit, currency=currency,
                             negative=negative, period_hint=period))

    found.sort(key=lambda x: x.start)
    return _merge_durations(text, found)


def _merge_durations(text: str, mentions: List[Mention]) -> List[Mention]:
    """'2 years 6 months' -> a single 30-month mention."""
    merged: List[Mention] = []
    for m in mentions:
        if (
            merged
            and m.kind == "duration"
            and merged[-1].kind == "duration"
            and merged[-1].unit == "years"
            and m.unit == "months"
            and re.fullmatch(r"\s*(?:and|,)?\s*", text[merged[-1].end:m.start])
        ):
            prev = merged[-1]
            merged[-1] = Mention("duration", prev.start, m.end, text[prev.start:m.end], prev.value + m.value,
                                 unit="months", negative=prev.negative)
        else:
            merged.append(m)
    return merged


def mark_ranges(text: str, mentions: List[Mention]) -> List[Tuple[Mention, Mention]]:
    """Flag adjacent mentions written as a range ('5-7 lakh', '3 to 5 years', 'between 5 and 7 lakh', '50k or 60k')."""
    pairs: List[Tuple[Mention, Mention]] = []
    numeric = ("money", "bare", "duration")
    for a, b in zip(mentions, mentions[1:]):
        if a.kind not in numeric or b.kind not in numeric or a.in_range or b.in_range:
            continue
        between = text[a.end:b.start]
        is_range = bool(RANGE_SEP.match(between)) or (
            bool(BETWEEN_AND.match(between)) and bool(re.search(r"\bbetween\s*$", text[:a.start]))
        )
        if not is_range:
            continue
        if a.kind == "duration" or b.kind == "duration":
            if not (a.kind in ("duration", "bare") and b.kind == "duration"):
                continue
        a.in_range = b.in_range = True
        pairs.append((a, b))
    return pairs
