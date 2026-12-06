"""The seasonal bullet relief rule. Boundaries match policy.config.

The reference interest function below is a separate copy of the half-even
product. Expectations are that copy, or literals written in the test. They are
not a second call of the function under test.
"""
from decimal import Decimal
from fractions import Fraction

import pytest

from policy.bullet import bullet_relief, bullet_schedule, extension_months, simple_interest_cents
from policy.config import CAP_MONTHS, FEE_CENTS, LOW_BAND_EXCLUSIVE_END, MID_BAND_INCLUSIVE_END, PENALTY_CENTS

TRIGGER = 10_000
PRINCIPAL = 10_000_000  # PHP 100,000 in cents
RATE_BPS = 300  # 3% a year, an input, not a fitted tier


def reference_simple_interest_cents(principal_cents: int, annual_rate_bps: int, months: int) -> int:
    """Half-even on one product. Kept here so the tests do not ask the module for the expected value."""
    if months == 0 or principal_cents == 0 or annual_rate_bps == 0:
        return 0
    numerator = principal_cents * annual_rate_bps * months
    denominator = 10_000 * 12
    quotient, remainder = divmod(numerator, denominator)
    twice = remainder * 2
    if twice < denominator:
        return quotient
    if twice > denominator:
        return quotient + 1
    return quotient if quotient % 2 == 0 else quotient + 1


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


def test_same_inputs_match_a_written_result():
    # severity = 1630/13630 = 163/1363, about 12.0%, so the high band wants 3 months.
    # One month is already used, and the cap leaves 2. Interest is one product:
    # 1,000,001 * 250 * 2 / 120,000 = 4166.6708..., which rounds half-up to 4167.
    result = bullet_relief(13630, 12000, 1_000_001, 250, months_already_extended=1)
    assert result.severity == Fraction(163, 1363)
    assert result.extension_months == 2
    assert result.interest_cents == 4167
    assert result.penalty_cents == 0
    assert result.fee_cents == 0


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


def test_principal_is_repaid_exactly_and_the_extra_is_simple_interest():
    cases = [(5_000_000, 200, 4, 0), (5_000_000, 200, 4, 3), (5_000_000, 400, 4, 1), (60_000, 1, 1, 1)]
    for principal, rate, term, extension in cases:
        schedule = bullet_schedule(principal, rate, term, extension)
        term_interest = reference_simple_interest_cents(principal, rate, term)
        full_interest = reference_simple_interest_cents(principal, rate, term + extension)
        assert schedule.due_at_original_maturity_cents - term_interest == principal
        assert schedule.due_at_extended_maturity_cents - full_interest == principal
        assert schedule.extension_interest_cents == full_interest - term_interest
        assert schedule.due_at_original_maturity_cents + schedule.extension_interest_cents == schedule.due_at_extended_maturity_cents
        assert schedule.total_paid_cents == principal + full_interest
        assert schedule.penalty_cents == 0
        assert schedule.fee_cents == 0


def test_rcef_style_four_month_loan_is_333_33_not_the_philrice_peso():
    # PHP 50,000 at 2% for 4 months. Interest is 100,000/3 cents, which rounds
    # half-to-even to 33,333 cents: PHP 333.33. A PhilRice example states P334.
    # The difference is under one peso, and this test keeps 333.33.
    schedule = bullet_schedule(5_000_000, 200, 4, 0)
    assert schedule.due_at_original_maturity_cents == 5_033_333
    assert schedule.extension_interest_cents == 0
    assert schedule.due_at_extended_maturity_cents == 5_033_333
    assert schedule.total_paid_cents == 5_033_333
    assert 5_033_333 - 5_000_000 == 33_333


def test_one_month_extension_interest_is_the_rounded_difference():
    # PHP 50,000 at 2% for 4 months, plus 1 month.
    # Interest for 4 months is 33,333. Interest for 5 months is 41,667.
    # The extension is 8,334. Interest for 1 month alone is 8,333.
    schedule = bullet_schedule(5_000_000, 200, 4, 1)
    assert schedule.due_at_original_maturity_cents == 5_033_333
    assert schedule.due_at_extended_maturity_cents == 5_041_667
    assert schedule.extension_interest_cents == 8_334
    assert reference_simple_interest_cents(5_000_000, 200, 1) == 8_333
    assert (
        schedule.due_at_original_maturity_cents + schedule.extension_interest_cents
        == schedule.due_at_extended_maturity_cents
    )


def test_schedule_matches_a_written_extended_result():
    # Same PHP 50,000 at 2% for 4 months, plus a 3-month extension.
    # 7 months of simple interest is 58,333 cents. The extension alone is 25,000 cents.
    schedule = bullet_schedule(5_000_000, 200, 4, 3)
    assert schedule.due_at_original_maturity_cents == 5_033_333
    assert schedule.extension_interest_cents == 25_000
    assert schedule.due_at_extended_maturity_cents == 5_058_333
    assert schedule.total_paid_cents == 5_058_333
    assert schedule.penalty_cents == 0
    assert schedule.fee_cents == 0


def test_an_extension_past_the_cap_is_rejected():
    with pytest.raises(ValueError):
        bullet_schedule(5_000_000, 200, 4, CAP_MONTHS + 1)


def test_present_value_of_simple_interest_is_reported_not_asserted_equal():
    """Print the gap. Do not require the extended schedule to match the baseline.

    Discounting at the loan's monthly rate, a later payment keeps the same
    present value only if it grows by compound interest on the whole amount
    already due. This schedule adds simple interest on the principal alone, so
    the delayed payment is smaller than that compound growth and its present
    value is lower. Rounding to cents moves the gap by a fraction of a cent
    as well. Equality is not asserted.
    """
    baseline = bullet_schedule(5_000_000, 200, 4, 0)
    extended = bullet_schedule(5_000_000, 200, 4, 3)
    monthly = Decimal(200) / Decimal(10_000) / Decimal(12)
    baseline_pv = Decimal(baseline.due_at_original_maturity_cents) / (Decimal(1) + monthly) ** 4
    extended_pv = Decimal(extended.due_at_extended_maturity_cents) / (Decimal(1) + monthly) ** 7
    print(
        f"PV cents baseline {baseline_pv:.4f} extended {extended_pv:.4f} "
        f"gap {extended_pv - baseline_pv:.4f}"
    )
