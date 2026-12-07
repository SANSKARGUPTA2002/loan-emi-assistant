"""Shared helpers for the tests.

``reference_emi`` is an INDEPENDENT implementation (plain floats, rates read straight from rules.json) used as the
oracle for expected values, so the tests do not just compare the code with itself.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

from loan_assistant import LoanAssistant
from loan_assistant.config import Settings

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "loan_assistant" / "data" / "rules.json").read_text(encoding="utf-8"))
SLABS = [(s["min_months"], s["max_months"], float(s["annual_rate_pct"])) for s in RULES["rate_card"]["slabs"]]
FOIR = float(RULES["eligibility"]["max_emi_to_income_ratio"]["value"])
MIN_INCOME = RULES["eligibility"]["min_monthly_income"]["value"]
FIXED_TIME = datetime(2026, 11, 30, 10, 0, 0)


def reference_rate(months: int) -> float:
    for lo, hi, rate in SLABS:
        if lo <= months <= hi:
            return rate
    raise ValueError(months)


def reference_emi_exact(principal: int, months: int) -> float:
    r = reference_rate(months) / 1200.0
    return principal * r * (1 + r) ** months / ((1 + r) ** months - 1)


def reference_emi(principal: int, months: int) -> int:
    return math.floor(reference_emi_exact(principal, months) + 0.5)


def reference_eligible(income: int, principal: int, months: int) -> bool:
    return income >= MIN_INCOME and reference_emi(principal, months) <= math.floor(income * FOIR + 1e-9)


def make_bot(faults: Optional[Dict[str, int]] = None, db_path: str = ":memory:", sessions_dir: Optional[str] = None) -> LoanAssistant:
    """A strict assistant (internal errors raise) with a fixed clock so created_at is reproducible."""
    return LoanAssistant(Settings(faults=dict(faults or {}), db_path=db_path, sessions_dir=sessions_dir),
                         clock=lambda: FIXED_TIME, strict=True)


def say(bot: LoanAssistant, *messages: str, session: str = "t"):
    """Send several messages and return the last reply."""
    reply = None
    for m in messages:
        reply = bot.respond(session, m)
    return reply
