"""EMI mathematics (reducing-balance loan) using ``decimal`` for exact arithmetic.

    EMI = P * r * (1 + r)^n / ((1 + r)^n - 1)

where ``P`` is the principal, ``r`` the monthly rate (annual % / 12 / 100) and
``n`` the number of monthly instalments. Money results are rounded half-up to
whole rupees, which is how the assistant presents them.
"""
from __future__ import annotations

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal, localcontext
from typing import Tuple, Union

Rate = Union[str, int, float, Decimal]

_PRECISION = 50


def _dec(x: Rate) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def monthly_rate(annual_rate_pct: Rate) -> Decimal:
    """Annual percentage rate -> monthly fractional rate (11.5 -> 0.0095833...)."""
    with localcontext() as ctx:
        ctx.prec = _PRECISION
        return _dec(annual_rate_pct) / Decimal(1200)


def emi_exact(principal: int, annual_rate_pct: Rate, months: int) -> Decimal:
    """Un-rounded EMI. Handles a zero rate (straight-line repayment)."""
    if principal <= 0 or months <= 0:
        raise ValueError("principal and months must be positive")
    with localcontext() as ctx:
        ctx.prec = _PRECISION
        r = monthly_rate(annual_rate_pct)
        p = Decimal(principal)
        if r == 0:
            return p / Decimal(months)
        growth = (Decimal(1) + r) ** months
        return p * r * growth / (growth - Decimal(1))


def round_rupee(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def emi(principal: int, annual_rate_pct: Rate, months: int) -> int:
    """EMI rounded to the nearest whole rupee."""
    return round_rupee(emi_exact(principal, annual_rate_pct, months))


def totals(emi_value: int, principal: int, months: int) -> Tuple[int, int]:
    """(total payable, total interest) when ``emi_value`` is paid for ``months``."""
    total_payable = emi_value * months
    return total_payable, total_payable - principal


def max_principal(max_emi: Union[int, Decimal], annual_rate_pct: Rate, months: int) -> Decimal:
    """Largest principal whose exact EMI does not exceed ``max_emi`` (inverse of ``emi_exact``)."""
    with localcontext() as ctx:
        ctx.prec = _PRECISION
        r = monthly_rate(annual_rate_pct)
        m = Decimal(max_emi)
        if r == 0:
            return m * Decimal(months)
        growth = (Decimal(1) + r) ** months
        return m * (growth - Decimal(1)) / (r * growth)


def floor_to(x: Decimal, step: int) -> int:
    """Round ``x`` down to a multiple of ``step`` (used to present 'up to ₹X' suggestions)."""
    return int((x / Decimal(step)).to_integral_value(rounding=ROUND_FLOOR)) * step
