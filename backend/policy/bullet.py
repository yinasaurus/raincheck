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

bullet_schedule prices a single repayment of that principal. The amount due at
a horizon is principal plus one simple-interest product for that horizon.
Extension interest is the extended product minus the original product, so
principal plus original interest plus extension interest equals the extended
amount exactly. The extension argument is a grant already produced by
extension_months, so the tier bands and the cap are not reimplemented here.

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


# The schedule calls this name so its extension argument does not hide the function.
_grant_months = extension_months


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


@dataclass(frozen=True)
class BulletSchedule:
    due_at_original_maturity_cents: int
    extension_interest_cents: int
    due_at_extended_maturity_cents: int
    total_paid_cents: int
    penalty_cents: int
    fee_cents: int


def bullet_schedule(
    principal_cents: int,
    annual_rate_bps: int,
    term_months: int,
    extension_months: int,
) -> BulletSchedule:
    """One repayment of principal, plus simple interest for the months it is outstanding.

    `extension_months` must be a grant from extension_months() (the tier and cap
    function above). This function does not choose a band. It rejects a grant
    the cap function would not issue, and it prices interest only through
    simple_interest_cents.
    """
    if term_months <= 0:
        raise ValueError("term must be positive")
    if extension_months < 0:
        raise ValueError("extension cannot be negative")
    largest_grant = _grant_months(Fraction(1))
    if extension_months > largest_grant:
        raise ValueError("extension exceeds the cap")
    term_interest = simple_interest_cents(principal_cents, annual_rate_bps, term_months)
    full_interest = simple_interest_cents(
        principal_cents, annual_rate_bps, term_months + extension_months
    )
    # Difference of the two rounded products, not a third rounding of the extension alone.
    extension_interest = full_interest - term_interest
    due_at_extended = principal_cents + full_interest + PENALTY_CENTS + FEE_CENTS
    return BulletSchedule(
        due_at_original_maturity_cents=principal_cents + term_interest,
        extension_interest_cents=extension_interest,
        due_at_extended_maturity_cents=principal_cents + full_interest,
        total_paid_cents=due_at_extended,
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
