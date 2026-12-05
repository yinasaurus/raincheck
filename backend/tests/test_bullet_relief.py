"""The seasonal bullet relief rule. Boundaries match policy.config."""
from fractions import Fraction

import pytest

from policy.bullet import bullet_relief, extension_months, simple_interest_cents
from policy.config import CAP_MONTHS, FEE_CENTS, LOW_BAND_EXCLUSIVE_END, MID_BAND_INCLUSIVE_END, PENALTY_CENTS

TRIGGER = 10_000
PRINCIPAL = 10_000_000  # PHP 100,000 in cents
RATE_BPS = 300  # 3% a year, an input, not a fitted tier


def observed_for(shortfall: Fraction) -> int:
    """Integer observed rainfall whose severity is exactly `shortfall`."""
    return TRIGGER - (TRIGGER * shortfall.numerator) // shortfall.denominator


def test_boundaries_match_the_documented_bands():
    # severity <= 0: no relief. Just under 5%: 1 month. 5% itself: 2 months.
    assert extension_months(Fraction(0)) == 0
    assert extension_months(LOW_BAND_EXCLUSIVE_END - Fraction(1, 10_000)) == 1
    assert extension_months(LOW_BAND_EXCLUSIVE_END) == 2
    # 10% itself is still the middle band. The next shortfall above 10% is the high band.
    assert extension_months(MID_BAND_INCLUSIVE_END) == 2
    assert extension_months(MID_BAND_INCLUSIVE_END + Fraction(1, 10_000)) == 3
    assert extension_months(Fraction(1)) == 3

    at_zero = bullet_relief(TRIGGER, TRIGGER, PRINCIPAL, RATE_BPS)
    assert at_zero.severity == 0 and at_zero.extension_months == 0
    just_under = bullet_relief(TRIGGER, observed_for(LOW_BAND_EXCLUSIVE_END) + 1, PRINCIPAL, RATE_BPS)
    assert just_under.severity < LOW_BAND_EXCLUSIVE_END
    assert just_under.extension_months == 1
    at_five = bullet_relief(TRIGGER, observed_for(LOW_BAND_EXCLUSIVE_END), PRINCIPAL, RATE_BPS)
    assert at_five.severity == LOW_BAND_EXCLUSIVE_END and at_five.extension_months == 2
    at_ten = bullet_relief(TRIGGER, observed_for(MID_BAND_INCLUSIVE_END), PRINCIPAL, RATE_BPS)
    assert at_ten.severity == MID_BAND_INCLUSIVE_END and at_ten.extension_months == 2
    above_ten = bullet_relief(TRIGGER, observed_for(MID_BAND_INCLUSIVE_END) - 1, PRINCIPAL, RATE_BPS)
    assert above_ten.severity > MID_BAND_INCLUSIVE_END and above_ten.extension_months == 3


def test_zero_shortfall_and_rainfall_above_the_trigger_give_no_relief():
    on_the_line = bullet_relief(TRIGGER, TRIGGER, PRINCIPAL, RATE_BPS)
    above = bullet_relief(TRIGGER, TRIGGER + 250, PRINCIPAL, RATE_BPS)
    assert on_the_line.extension_months == 0 and on_the_line.interest_cents == 0
    assert above.extension_months == 0 and above.interest_cents == 0
    assert above.severity < 0


def test_greater_shortfall_never_gives_less_relief():
    previous = -1
    for observed in range(TRIGGER, -1, -1):
        granted = bullet_relief(TRIGGER, observed, PRINCIPAL, RATE_BPS).extension_months
        assert granted >= previous
        previous = granted
    # The same order holds when two months of the cap are already used.
    previous = -1
    for observed in range(TRIGGER, -1, -1):
        granted = bullet_relief(TRIGGER, observed, PRINCIPAL, RATE_BPS, months_already_extended=2).extension_months
        assert granted >= previous
        previous = granted


def test_extension_never_exceeds_the_cap():
    for already in range(CAP_MONTHS + 1):
        for observed in (TRIGGER, TRIGGER - 1, int(TRIGGER * 0.95), int(TRIGGER * 0.90), 0):
            result = bullet_relief(TRIGGER, observed, PRINCIPAL, RATE_BPS, months_already_extended=already)
            assert result.extension_months <= CAP_MONTHS
            assert already + result.extension_months <= CAP_MONTHS
    # A full high-band grant, then another shortfall, cannot add a fourth month.
    first = bullet_relief(TRIGGER, 0, PRINCIPAL, RATE_BPS)
    assert first.extension_months == 3
    second = bullet_relief(TRIGGER, 0, PRINCIPAL, RATE_BPS, months_already_extended=first.extension_months)
    assert second.extension_months == 0
    # Two months already used leaves room for one, even when the band asks for three.
    capped = bullet_relief(TRIGGER, 0, PRINCIPAL, RATE_BPS, months_already_extended=2)
    assert capped.extension_months == 1


def test_same_inputs_always_return_the_same_result():
    first = bullet_relief(13630, 12000, 1_000_001, 250, months_already_extended=1)
    second = bullet_relief(13630, 12000, 1_000_001, 250, months_already_extended=1)
    assert first == second


def test_interest_is_integer_cents_simple_and_uncapped_by_fees():
    one_month = simple_interest_cents(PRINCIPAL, RATE_BPS, 1)
    three_months = simple_interest_cents(PRINCIPAL, RATE_BPS, 3)
    # 100,000 at 3% for 1 month is exactly 250.00; three months is three times that, not compound.
    assert one_month == 25_000
    assert three_months == 75_000
    assert three_months == 3 * one_month
    # An exact half cent rounds once, to the even integer, on the whole product.
    assert simple_interest_cents(60_000, 1, 1) == 0
    assert simple_interest_cents(180_000, 1, 1) == 2
    granted = bullet_relief(TRIGGER, 0, PRINCIPAL, RATE_BPS)
    assert isinstance(granted.interest_cents, int)
    assert granted.interest_cents == three_months
    assert granted.penalty_cents == PENALTY_CENTS == 0
    assert granted.fee_cents == FEE_CENTS == 0
    # The capped month is charged once. It is not the uncapped three-month interest.
    capped = bullet_relief(TRIGGER, 0, PRINCIPAL, RATE_BPS, months_already_extended=2)
    assert capped.interest_cents == one_month


def test_zero_rate_or_zero_principal_charges_no_interest():
    assert bullet_relief(TRIGGER, 0, PRINCIPAL, 0).interest_cents == 0
    assert bullet_relief(TRIGGER, 0, 0, RATE_BPS).interest_cents == 0
    assert bullet_relief(TRIGGER, 0, 0, RATE_BPS).extension_months == 3


@pytest.mark.parametrize(
    "kwargs",
    [
        {"trigger": 0, "observed": 0, "principal_cents": PRINCIPAL, "annual_rate_bps": RATE_BPS},
        {"trigger": TRIGGER, "observed": -1, "principal_cents": PRINCIPAL, "annual_rate_bps": RATE_BPS},
        {"trigger": TRIGGER, "observed": 0, "principal_cents": -1, "annual_rate_bps": RATE_BPS},
        {"trigger": TRIGGER, "observed": 0, "principal_cents": PRINCIPAL, "annual_rate_bps": -1},
        {"trigger": TRIGGER, "observed": 0, "principal_cents": PRINCIPAL, "annual_rate_bps": RATE_BPS, "months_already_extended": -1},
        {"trigger": TRIGGER, "observed": 0, "principal_cents": PRINCIPAL, "annual_rate_bps": RATE_BPS, "months_already_extended": CAP_MONTHS + 1},
    ],
)
def test_invalid_inputs_are_rejected(kwargs):
    with pytest.raises(ValueError):
        bullet_relief(**kwargs)
