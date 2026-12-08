"""Eligibility engine: applies the sample rules to one set of inputs.

Given a monthly income, loan amount and tenure it looks up the rate-card slab,
computes the EMI and evaluates four rules. When the EMI-to-income rule is the
only obstacle it also computes two *actionable alternatives* using the same
rules, so the assistant never has to invent a suggestion:

* the largest amount that is eligible for the same tenure, and
* the shortest tenure at which the same amount is eligible.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional

from ..formatting import inr
from ..models import RuleCheck
from . import emi as emi_math
from .rulebook import RuleBook

SUGGESTION_STEP = 1000  # suggested amounts are rounded down to a multiple of this


@dataclass
class Evaluation:
    eligible: bool
    checks: List[RuleCheck]
    emi: int
    annual_rate_pct: str
    slab_id: str
    slab_label: str
    total_payable: int
    total_interest: int
    emi_to_income_pct: str
    max_emi_allowed: int
    max_amount_same_tenure: Optional[int] = None
    min_tenure_same_amount: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _max_emi_allowed(rb: RuleBook, income: int) -> int:
    return int((Decimal(income) * rb.foir_cap).to_integral_value(rounding=ROUND_FLOOR))


def max_amount_for_tenure(rb: RuleBook, income: int, tenure: int) -> Optional[int]:
    """Largest eligible amount (multiple of ₹1,000) for ``tenure``, or ``None`` if even the minimum loan fails."""
    cap = _max_emi_allowed(rb, income)
    rate = rb.slab_for_tenure(tenure).annual_rate_pct
    candidate = emi_math.floor_to(emi_math.max_principal(cap, rate, tenure), SUGGESTION_STEP)
    candidate = min(candidate, rb.max_amount)
    # the closed form uses the exact EMI; the product rounds EMI to rupees, so verify and step down
    while candidate >= rb.min_amount and emi_math.emi(candidate, rate, tenure) > cap:
        candidate -= SUGGESTION_STEP
    return candidate if candidate >= rb.min_amount else None


def shortest_tenure_for_amount(rb: RuleBook, income: int, amount: int) -> Optional[int]:
    """Smallest tenure (months) at which ``amount`` fits the EMI limit, scanning every allowed tenure."""
    cap = _max_emi_allowed(rb, income)
    for months in range(rb.min_tenure, rb.max_tenure + 1):
        rate = rb.slab_for_tenure(months).annual_rate_pct
        if emi_math.emi(amount, rate, months) <= cap:
            return months
    return None


def evaluate(rb: RuleBook, monthly_income: int, loan_amount: int, tenure_months: int) -> Evaluation:
    """Apply every rule to the inputs. The inputs must already satisfy ``RuleBook.validate_slot``."""
    slab = rb.slab_for_tenure(tenure_months)
    rate = slab.annual_rate_pct
    emi_value = emi_math.emi(loan_amount, rate, tenure_months)
    total_payable, total_interest = emi_math.totals(emi_value, loan_amount, tenure_months)
    ratio = (Decimal(emi_value) / Decimal(monthly_income) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    cap = _max_emi_allowed(rb, monthly_income)
    foir_pct = f"{rb.foir_cap * 100:.0f}"

    amount_ok = rb.min_amount <= loan_amount <= rb.max_amount
    tenure_ok = rb.min_tenure <= tenure_months <= rb.max_tenure
    income_ok = monthly_income >= rb.min_income
    foir_ok = emi_value <= cap

    checks = [
        RuleCheck(
            rb.amount_rule,
            "Loan amount within product limits",
            amount_ok,
            f"{inr(loan_amount)} against the allowed {inr(rb.min_amount)}–{inr(rb.max_amount)}",
        ),
        RuleCheck(
            rb.tenure_rule,
            "Tenure within product limits",
            tenure_ok,
            f"{tenure_months} months against the allowed {rb.min_tenure}–{rb.max_tenure} months",
        ),
        RuleCheck(
            rb.income_rule,
            "Minimum monthly income",
            income_ok,
            f"{inr(monthly_income)} against the minimum {inr(rb.min_income)}",
        ),
        RuleCheck(
            rb.foir_rule,
            f"EMI within {foir_pct}% of monthly income",
            foir_ok,
            f"EMI {inr(emi_value)} is {ratio}% of income; limit {foir_pct}% = {inr(cap)}",
        ),
    ]

    max_amount = min_tenure = None
    if income_ok and not foir_ok:
        max_amount = max_amount_for_tenure(rb, monthly_income, tenure_months)
        min_tenure = shortest_tenure_for_amount(rb, monthly_income, loan_amount)

    return Evaluation(
        eligible=all(c.passed for c in checks),
        checks=checks,
        emi=emi_value,
        annual_rate_pct=f"{rate:.2f}",
        slab_id=slab.slab_id,
        slab_label=slab.label,
        total_payable=total_payable,
        total_interest=total_interest,
        emi_to_income_pct=str(ratio),
        max_emi_allowed=cap,
        max_amount_same_tenure=max_amount,
        min_tenure_same_amount=min_tenure,
    )
