"""Viability arithmetic. Expected values are literals or the reference below.

The reference is not a call into policy.viability. Nothing here is the demo.
"""
from decimal import Decimal
from fractions import Fraction

import pytest

from policy.bullet import extension_months
from policy.viability import (
    EXAMPLE_BOOK_LOANS,
    EXAMPLE_PRINCIPAL_CENTS,
    FREQUENCY_BASELINE,
    FROM_SOURCE,
    ILLUSTRATIVE,
    RATE_FROM_SOURCE_BPS,
    RATE_SENSITIVITY_BPS,
    SHARE_FINANCED,
    better_off_only_if,
    borrower_event,
    break_even_delta_p,
    funding_brackets,
    lender_event,
    portfolio_liquidity,
    present_value_cents,
)

PRINCIPAL = 5_000_000


def reference_break_even(net_cost_cents: int, loss_given_default: Fraction, exposure_cents: int) -> Fraction:
    """net cost / (loss given default x exposure). Independent of the module."""
    return Fraction(net_cost_cents) / (loss_given_default * exposure_cents)


def test_two_scenarios_match_written_interest_and_extension():
    # PHP 50,000 at 200 bps for 4 months. A 3% shortfall is the low band: 1 month.
    # Term interest 33,333 cents. Five months round half-even to 41,667.
    # The extra is 8,334, one cent off the one-month product of 8,333.
    low = borrower_event(PRINCIPAL, 200, 4, Fraction(3, 100))
    assert low.extension_months == 1
    assert low.date_shift_months == 1
    assert low.due_at_original_maturity_cents == 5_033_333
    assert low.due_at_extended_maturity_cents == 5_041_667
    assert low.extra_interest_cents == 8_334

    # Same principal and rate, 6-month term, 12% shortfall: the high band, 3 months.
    # Six months of interest is 50,000 cents. Nine months is 75,000. Extra is 25,000.
    high = borrower_event(PRINCIPAL, 200, 6, Fraction(12, 100))
    assert high.extension_months == 3
    assert high.date_shift_months == 3
    assert high.due_at_original_maturity_cents == 5_050_000
    assert high.due_at_extended_maturity_cents == 5_075_000
    assert high.extra_interest_cents == 25_000


def test_break_even_on_a_toy_case_matches_the_reference():
    # 1,000 cents of net cost, half the exposure is lost in default, exposure 1,000 pesos.
    # 1000 / (1/2 x 100000) = 1/50, which is 2 percentage points.
    toy_cost = 1_000
    toy_lgd = Fraction(1, 2)
    toy_exposure = 100_000
    assert break_even_delta_p(toy_cost, toy_lgd, toy_exposure) == Fraction(1, 50)
    assert break_even_delta_p(toy_cost, toy_lgd, toy_exposure) == reference_break_even(
        toy_cost, toy_lgd, toy_exposure
    )
    sentence = better_off_only_if(Fraction(1, 50))
    assert sentence == (
        "the lender is better off only if relief lowers default by at least 2 percentage points"
    )


def test_more_extension_never_lowers_borrower_cost_and_higher_funding_never_raises_lender_net():
    shortfalls = (Fraction(0), Fraction(3, 100), Fraction(7, 100), Fraction(12, 100))
    previous_extra = -1
    previous_due = -1
    for shortfall in shortfalls:
        event = borrower_event(PRINCIPAL, RATE_FROM_SOURCE_BPS, 4, shortfall)
        assert event.extension_months == extension_months(shortfall)
        assert event.extra_interest_cents >= previous_extra
        assert event.due_at_extended_maturity_cents >= previous_due
        previous_extra = event.extra_interest_cents
        previous_due = event.due_at_extended_maturity_cents

    previous_net = None
    for cost_of_funds in range(0, 1_001, 25):
        lender = lender_event(
            PRINCIPAL,
            RATE_FROM_SOURCE_BPS,
            4,
            Fraction(12, 100),
            cost_of_funds,
            FREQUENCY_BASELINE,
            Fraction(1, 1),
        )
        if previous_net is not None:
            assert lender.net_effect_cents <= previous_net
        previous_net = lender.net_effect_cents


def test_zero_frequency_gives_zero_expected_cost():
    quiet = lender_event(
        PRINCIPAL, 200, 4, Fraction(12, 100), 400, Fraction(0), Fraction(2, 5)
    )
    assert quiet.expected_cost_per_loan_year_cents == 0
    assert quiet.net_cost_cents != 0


def test_one_case_matches_a_written_result():
    # PHP 50,000, 200 bps, 4 months, 7% shortfall (2 months), funding rate 0,
    # frequency 3/26, loss given default 1. Written here, not copied from a call.
    lender = lender_event(
        PRINCIPAL, 200, 4, Fraction(7, 100), 0, Fraction(3, 26), Fraction(1, 1)
    )
    assert lender.interest_income_gained_cents == 16_667
    assert lender.funding_cost_cents == 0
    assert lender.net_effect_cents == 16_667
    assert lender.net_cost_cents == -16_667
    assert lender.expected_cost_per_loan_year_cents == Fraction(-50_001, 26)
    assert lender.break_even_delta_p == Fraction(-16_667, 5_000_000)
    assert lender.break_even_delta_p_per_loan_year == Fraction(3, 26) * Fraction(-16_667, 5_000_000)
    assert lender.present_value_difference_cents == Decimal("-123.517811084772693762177")
    assert "lowers default" in better_off_only_if(lender.break_even_delta_p)


def test_present_value_matches_the_written_three_month_gap():
    # The 4-month loan extended by 3 months. Discounted at 200 bps.
    # Written from the same monthly discount, to four decimal cents.
    gap = present_value_cents(5_058_333, 200, 7) - present_value_cents(5_033_333, 200, 4)
    assert gap.quantize(Decimal("0.0001")) == Decimal("-206.2148")


def test_the_example_principal_is_not_scaled_by_the_share_a_second_time():
    assert EXAMPLE_PRINCIPAL_CENTS == PRINCIPAL
    assert SHARE_FINANCED == Fraction(90, 100)
    event = lender_event(
        EXAMPLE_PRINCIPAL_CENTS, RATE_FROM_SOURCE_BPS, 4, Fraction(3, 100), 0, Fraction(3, 26), Fraction(1)
    )
    assert event.break_even_delta_p == Fraction(event.net_cost_cents, EXAMPLE_PRINCIPAL_CENTS)
    assert event.break_even_delta_p != Fraction(event.net_cost_cents, EXAMPLE_PRINCIPAL_CENTS * 90 // 100)


def test_funding_brackets_sit_either_side_of_each_loan_rate():
    assert funding_brackets(RATE_FROM_SOURCE_BPS) == (0, 400)
    assert funding_brackets(RATE_SENSITIVITY_BPS) == (200, 600)
    assert RATE_SENSITIVITY_BPS != RATE_FROM_SOURCE_BPS


def test_labels_keep_the_source_rate_apart_from_the_illustrative_one():
    from policy.viability import PARAMETERS

    labels = {item.name: item.label for item in PARAMETERS}
    assert labels["annual_rate_bps"] == FROM_SOURCE
    assert labels["annual_rate_bps_sensitivity"] == ILLUSTRATIVE
    assert labels["cost_of_funds_bps"] == ILLUSTRATIVE
    assert labels["loss_given_default"] == ILLUSTRATIVE


@pytest.mark.parametrize(
    "kwargs",
    [
        {"net_cost_cents": 1, "loss_given_default": Fraction(0), "exposure_cents": 100},
        {"net_cost_cents": 1, "loss_given_default": Fraction(3, 2), "exposure_cents": 100},
        {"net_cost_cents": 1, "loss_given_default": Fraction(1, 2), "exposure_cents": 0},
    ],
)
def test_break_even_rejects_a_missing_loss_or_exposure(kwargs):
    with pytest.raises(ValueError):
        break_even_delta_p(**kwargs)


def reference_half_even(numerator: int, denominator: int) -> int:
    """Independent of policy.viability. Nearest integer, exact half to even."""
    quotient, remainder = divmod(numerator, denominator)
    twice = remainder * 2
    if twice < denominator:
        return quotient
    if twice > denominator:
        return quotient + 1
    return quotient if quotient % 2 == 0 else quotient + 1


def reference_carrying_cost(loans: int, principal: int, cost_of_funds_bps: int, months: int) -> int:
    """Round one loan, then multiply. Independent of policy.viability."""
    if months == 0 or principal == 0 or cost_of_funds_bps == 0:
        return 0
    return loans * reference_half_even(principal * cost_of_funds_bps * months, 120_000)


def reference_extension_interest(loans: int, principal: int, rate_bps: int, term: int, months: int) -> int:
    """Extended product minus term product, each rounded once, then times the book."""
    full = reference_half_even(principal * rate_bps * (term + months), 120_000)
    term_interest = reference_half_even(principal * rate_bps * term, 120_000)
    return loans * (full - term_interest)


def test_a_zone_moves_the_whole_book_together():
    # 100 identical PHP 50,000 loans at 2% for 4 months. Written here.
    # Term interest is 33,333 cents. Extension interest is 8,334, 16,667, 25,000.
    # Carrying cost at 400 bps is 16,667, 33,333, and 50,000 cents per loan.
    # Net cost is carrying cost minus extension interest: 8,333, 16,666, 25,000.
    # The book is 100 times one loan, not 100 times a relief frequency.
    assert EXAMPLE_BOOK_LOANS == 100
    book = 100 * PRINCIPAL
    maturing = 100 * 5_033_333
    # due later, carrying cost, share of principal, extension interest, net cost
    expected = {
        1: (504_166_700, 1_666_700, Fraction(16_667, 5_000_000), 833_400, 833_300),
        2: (505_000_000, 3_333_300, Fraction(33_333, 5_000_000), 1_666_700, 1_666_600),
        3: (505_833_300, 5_000_000, Fraction(1, 100), 2_500_000, 2_500_000),
    }
    per_loan_net = {1: 8_333, 2: 16_666, 3: 25_000}
    shortfall_for = {1: Fraction(3, 100), 2: Fraction(7, 100), 3: Fraction(12, 100)}
    for months, (due_later, carrying, share, earned, net) in expected.items():
        row = portfolio_liquidity(100, PRINCIPAL, 200, 4, months, 400)
        assert row.label == ILLUSTRATIVE
        assert row.carrying_cost_name == (
            "funding cost of carrying the extension (gross, before extension interest)"
        )
        assert row.principal_moved_cents == book
        assert row.interest_moved_cents == 100 * 33_333
        assert row.amount_leaving_original_month_cents == maturing
        assert row.maturing_book_cents == maturing
        assert row.cash_not_arriving_share_of_maturing_book == 1
        assert row.amount_due_at_extended_month_cents == due_later
        assert row.carrying_cost_gross_cents == carrying
        assert row.carrying_cost_gross_cents == reference_carrying_cost(100, PRINCIPAL, 400, months)
        assert row.extension_interest_earned_cents == earned
        assert row.extension_interest_earned_cents == reference_extension_interest(
            100, PRINCIPAL, 200, 4, months
        )
        assert row.net_cost_cents == net
        assert row.net_cost_cents == carrying - earned
        assert row.book_cents == book
        assert row.carrying_cost_share_of_book == share
        one = lender_event(
            PRINCIPAL, 200, 4, shortfall_for[months], 400, Fraction(0), Fraction(1)
        )
        assert one.net_cost_cents == per_loan_net[months]
        assert row.net_cost_cents == 100 * one.net_cost_cents
        assert row.extension_interest_earned_cents == 100 * one.interest_income_gained_cents
        assert row.carrying_cost_gross_cents == 100 * one.funding_cost_cents
        assert "perfectly correlated" in row.note
        assert "main constraint" in row.main_constraint
        quiet = portfolio_liquidity(100, PRINCIPAL, 200, 4, months, 0)
        assert quiet.carrying_cost_gross_cents == 0
        assert quiet.carrying_cost_share_of_book == 0
        assert quiet.extension_interest_earned_cents == earned
        assert quiet.net_cost_cents == -earned
        assert quiet.principal_moved_cents == book
        assert quiet.cash_not_arriving_share_of_maturing_book == 1
