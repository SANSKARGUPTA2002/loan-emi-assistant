"""Loads the sample rules (data/rules.json) and validates user-supplied values against them.

Two kinds of rules exist and are kept apart on purpose:

* **Validation** (this module): is the value allowed at all? e.g. a loan of
  ₹30,000 is below the product minimum (R-AMT-01), so the user is asked again.
* **Eligibility** (``eligibility.py``): given valid inputs, would the applicant
  qualify? e.g. an EMI above 40% of income fails R-FOIR-01.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..errors import RecordNotFound
from ..formatting import inr, slab_label
from ..models import Slot

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@dataclass(frozen=True)
class RateSlab:
    slab_id: str
    min_months: int
    max_months: int
    annual_rate_pct: Decimal

    @property
    def label(self) -> str:
        return slab_label(self.min_months, self.max_months)


@dataclass(frozen=True)
class ValidationIssue:
    """Why a value was rejected (structured; the NLG module turns it into text)."""

    slot: Slot
    rule_id: str
    kind: str  # "not_positive" | "too_low" | "too_high"
    value: int
    minimum: Optional[int]
    maximum: Optional[int]


class RuleBook:
    def __init__(self, data: Dict[str, Any]) -> None:
        self.raw = data
        self.product_name: str = data["product"]["name"]
        lim = data["limits"]
        self.amount_rule = lim["loan_amount"]["rule_id"]
        self.min_amount: int = int(lim["loan_amount"]["min"])
        self.max_amount: int = int(lim["loan_amount"]["max"])
        self.tenure_rule = lim["tenure_months"]["rule_id"]
        self.min_tenure: int = int(lim["tenure_months"]["min"])
        self.max_tenure: int = int(lim["tenure_months"]["max"])
        plaus = lim["monthly_income_plausible"]
        self.income_plausible_rule = plaus["rule_id"]
        self.income_plausible_min: int = int(plaus["min"])
        self.income_plausible_max: int = int(plaus["max"])
        self.income_period_check_above: int = int(plaus["period_check_above"])
        elig = data["eligibility"]
        self.income_rule = elig["min_monthly_income"]["rule_id"]
        self.min_income: int = int(elig["min_monthly_income"]["value"])
        self.foir_rule = elig["max_emi_to_income_ratio"]["rule_id"]
        self.foir_cap: Decimal = Decimal(str(elig["max_emi_to_income_ratio"]["value"]))
        self.rate_rule = data["rate_card"]["rule_id"]
        self.slabs: List[RateSlab] = [
            RateSlab(s["slab_id"], int(s["min_months"]), int(s["max_months"]), Decimal(str(s["annual_rate_pct"])))
            for s in data["rate_card"]["slabs"]
        ]

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path: Optional[Path] = None) -> "RuleBook":
        path = Path(path) if path else DATA_DIR / "rules.json"
        with open(path, encoding="utf-8") as fh:
            return cls(json.load(fh))

    # ------------------------------------------------------------------ lookups
    def slab_for_tenure(self, months: int) -> RateSlab:
        for slab in self.slabs:
            if slab.min_months <= months <= slab.max_months:
                return slab
        raise RecordNotFound(f"no rate-card slab covers a tenure of {months} months")

    # ------------------------------------------------------------------ validation
    def validate_slot(self, slot: Slot, value: int) -> Optional[ValidationIssue]:
        """Return a ``ValidationIssue`` if ``value`` is not allowed for ``slot``, else ``None``."""
        if slot == Slot.AMOUNT:
            return self._range_check(slot, value, self.amount_rule, self.min_amount, self.max_amount)
        if slot == Slot.TENURE:
            return self._range_check(slot, value, self.tenure_rule, self.min_tenure, self.max_tenure)
        return self._range_check(
            slot, value, self.income_plausible_rule, self.income_plausible_min, self.income_plausible_max
        )

    @staticmethod
    def _range_check(slot: Slot, value: int, rule_id: str, lo: int, hi: int) -> Optional[ValidationIssue]:
        if value <= 0:
            return ValidationIssue(slot, rule_id, "not_positive", value, lo, hi)
        if value < lo:
            return ValidationIssue(slot, rule_id, "too_low", value, lo, hi)
        if value > hi:
            return ValidationIssue(slot, rule_id, "too_high", value, lo, hi)
        return None

    # ------------------------------------------------------------------ helpers for text
    def rate_table_text(self) -> str:
        return "; ".join(f"{s.label}: {s.annual_rate_pct:.2f}% p.a. ({s.slab_id})" for s in self.slabs)

    def placeholders(self) -> Dict[str, str]:
        """Values substituted into the knowledge-base passages."""
        return {
            "product_name": self.product_name,
            "amount_min": inr(self.min_amount),
            "amount_max": inr(self.max_amount),
            "tenure_min": str(self.min_tenure),
            "tenure_max": str(self.max_tenure),
            "tenure_min_years": f"{self.min_tenure / 12:g}",
            "tenure_max_years": f"{self.max_tenure / 12:g}",
            "income_min": inr(self.min_income),
            "foir_pct": f"{self.foir_cap * 100:.0f}%",
            "rate_table": self.rate_table_text(),
        }
