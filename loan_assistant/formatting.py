"""Display helpers shared by the back-end, the NLG module and the reports.

All money values in the system are whole rupees (``int``); all tenures are
whole months (``int``). These helpers only turn them into readable text.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Union

Number = Union[int, float, Decimal]


def inr(amount: Number) -> str:
    """Format rupees with Indian digit grouping: 600000 -> ``₹6,00,000``."""
    n = int(amount)
    sign = "-" if n < 0 else ""
    digits = str(abs(n))
    if len(digits) <= 3:
        grouped = digits
    else:
        head, tail = digits[:-3], digits[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        grouped = ",".join(parts + [tail])
    return f"{sign}₹{grouped}"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def months_text(months: int) -> str:
    """48 -> ``48 months (4 years)``; 30 -> ``30 months (2 years 6 months)``."""
    months = int(months)
    if months < 12:
        return _plural(months, "month")
    years, rem = divmod(months, 12)
    approx = _plural(years, "year") if rem == 0 else f"{_plural(years, 'year')} {_plural(rem, 'month')}"
    return f"{_plural(months, 'month')} ({approx})"


def pct(value: Union[str, Decimal, float], places: int = 2) -> str:
    """11.5 -> ``11.50%``."""
    return f"{Decimal(str(value)):.{places}f}%"


def slab_label(min_months: int, max_months: int) -> str:
    return f"{min_months}–{max_months} months"
