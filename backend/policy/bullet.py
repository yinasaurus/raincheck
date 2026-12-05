"""Pure relief rule for a seasonal bullet loan.

severity = (trigger - observed) / trigger.

Bands, from policy.config, which cites docs/v2_decisions.txt item 6:
  severity <= 0            no extension
  0 < severity < 5%        1 month
  5% <= severity <= 10%    2 months
  severity > 10%           3 months

The months actually granted, added to months already extended on this loan,
never exceed the cap. Interest is simple interest on the unpaid principal for
the months granted: one product, principal x annual rate x months/12, rounded
to the nearest cent, halves to even. It is not compounded. There is no penalty
and no fee.

Not wired into the demo or the contract.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from policy.config import (
    CAP_MONTHS,
    FEE_CENTS,
    HIGH_EXTENSION_MONTHS,
    LOW_BAND_EXCLUSIVE_END,
    LOW_EXTENSION_MONTHS,
    MID_BAND_INCLUSIVE_END,
    MID_EXTENSION_MONTHS,
    PENALTY_CENTS,
    ZERO_SHORTFALL,
)

_RATE_DENOMINATOR = 10_000
_MONTHS_PER_YEAR = 12


@dataclass(frozen=True)
class BulletRelief:
    severity: Fraction
    extension_months: int
    interest_cents: int
    penalty_cents: int
    fee_cents: int


def severity(trigger: int, observed: int) -> Fraction:
    if trigger <= 0:
        raise ValueError("trigger must be positive")
    if observed < 0:
        raise ValueError("observed rainfall cannot be negative")
    return Fraction(trigger - observed, trigger)


def extension_months(shortfall: Fraction, months_already_extended: int = 0) -> int:
    """Months granted this time. The loan's running total stays within the cap."""
    if months_already_extended < 0 or months_already_extended > CAP_MONTHS:
        raise ValueError("months already extended must be from 0 through the cap")
    if shortfall <= ZERO_SHORTFALL:
        wanted = 0
    elif shortfall < LOW_BAND_EXCLUSIVE_END:
        wanted = LOW_EXTENSION_MONTHS
    elif shortfall <= MID_BAND_INCLUSIVE_END:
        wanted = MID_EXTENSION_MONTHS
    else:
        wanted = HIGH_EXTENSION_MONTHS
    room = CAP_MONTHS - months_already_extended
    return min(wanted, room)


def simple_interest_cents(principal_cents: int, annual_rate_bps: int, months: int) -> int:
    """Simple interest for `months`, in integer cents. No compounding."""
    if principal_cents < 0 or annual_rate_bps < 0 or months < 0:
        raise ValueError("principal, rate, and months cannot be negative")
    if months == 0 or principal_cents == 0 or annual_rate_bps == 0:
        return 0
    numerator = principal_cents * annual_rate_bps * months
    return _round_half_even(numerator, _RATE_DENOMINATOR * _MONTHS_PER_YEAR)


def bullet_relief(
    trigger: int,
    observed: int,
    principal_cents: int,
    annual_rate_bps: int,
    months_already_extended: int = 0,
) -> BulletRelief:
    shortfall = severity(trigger, observed)
    granted = extension_months(shortfall, months_already_extended)
    return BulletRelief(
        severity=shortfall,
        extension_months=granted,
        interest_cents=simple_interest_cents(principal_cents, annual_rate_bps, granted),
        penalty_cents=PENALTY_CENTS,
        fee_cents=FEE_CENTS,
    )


def _round_half_even(numerator: int, denominator: int) -> int:
    """Nearest integer, with an exact half rounded to the even integer."""
    quotient, remainder = divmod(numerator, denominator)
    twice = remainder * 2
    if twice < denominator:
        return quotient
    if twice > denominator:
        return quotient + 1
    return quotient if quotient % 2 == 0 else quotient + 1
