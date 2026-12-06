"""Arithmetic for one seasonal bullet loan under a maturity extension.

Every input is a labelled parameter. FROM_SOURCE means docs/loan_structures.txt
attributes the figure to an opened program document. RAINFALL_HISTORY means a
count on this project's cached seasons. ILLUSTRATIVE means everything else.
An illustrative number is not a measured rate, cost, or loss.

The functions call extension_months and bullet_schedule. They do not choose
tier cuts of their own. Nothing here is imported by the demo, the oracle, the
contract, or backend/chain/schedule.py. No result is evidence that relief is
viable or that a lender would offer it.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from policy.bullet import bullet_schedule, extension_months, simple_interest_cents

FROM_SOURCE = "FROM_SOURCE"
ILLUSTRATIVE = "ILLUSTRATIVE"
RAINFALL_HISTORY = "RAINFALL_HISTORY"

# ERCA-RCEF worked example of the amount borrowed. FROM_SOURCE.
EXAMPLE_PRINCIPAL_CENTS = 5_000_000

# Ceiling of project cost financed, ERCA-RCEF and ACEF direct lending.
# FROM_SOURCE as a sizing parameter. The example principal is already the
# borrowed amount, so this share is not applied a second time.
SHARE_FINANCED = Fraction(90, 100)

# Direct farmer rate in the ERCA-RCEF brochure. FROM_SOURCE.
RATE_FROM_SOURCE_BPS = 200

# Not in the opened program documents. ILLUSTRATIVE sensitivity.
RATE_SENSITIVITY_BPS = 400

# The brochure's worked example pays after 4 months. FROM_SOURCE as that example.
TERM_EXAMPLE_MONTHS = 4

# A 180-day note counted as six months. The brochure says 180 days, not six
# months, so the month count is ILLUSTRATIVE.
TERM_NOTE_MONTHS = 6

# Shortfalls chosen so the existing tier function returns 1, 2, and 3 months.
# ILLUSTRATIVE. They are not the three historical relief years.
SHORTFALLS = (Fraction(3, 100), Fraction(7, 100), Fraction(12, 100))

# Three fires in 26 complete seasons on the cached rainfall record.
# RAINFALL_HISTORY. Not a forecast.
FREQUENCY_BASELINE = Fraction(3, 26)

# ILLUSTRATIVE sensitivities around that count.
FREQUENCY_LOWER = Fraction(1, 26)
FREQUENCY_HIGHER = Fraction(6, 26)

# ILLUSTRATIVE. Not a loss study.
LOSS_GIVEN_DEFAULT = (Fraction(2, 5), Fraction(1, 1))

# ILLUSTRATIVE. Not used as evidence of how often loans default.
DEFAULT_PROBABILITY = (Fraction(1, 50), Fraction(1, 20), Fraction(1, 10))

# ILLUSTRATIVE funding rates sit 200 basis points either side of the loan
# rate, and the lower one is not taken below zero. They bracket the loan rate.
_FUNDING_GAP_BPS = 200


@dataclass(frozen=True)
class Parameter:
    name: str
    label: str
    note: str


PARAMETERS = (
    Parameter("principal_cents", FROM_SOURCE, "ERCA-RCEF example, PHP 50,000."),
    Parameter("share_financed", FROM_SOURCE, "Up to 90% of project cost. Not applied twice."),
    Parameter("annual_rate_bps", FROM_SOURCE, "Direct farmer rate, 2% a year."),
    Parameter("annual_rate_bps_sensitivity", ILLUSTRATIVE, "400 basis points. Not a program rate."),
    Parameter("term_months_example", FROM_SOURCE, "The brochure example pays after 4 months."),
    Parameter("term_months_note", ILLUSTRATIVE, "Six months as a stand-in for a 180-day note."),
    Parameter("shortfall", ILLUSTRATIVE, "3%, 7%, and 12%, so each tier is exercised."),
    Parameter("relief_frequency", RAINFALL_HISTORY, "3 of 26 cached seasons. The other two frequencies are illustrative."),
    Parameter("cost_of_funds_bps", ILLUSTRATIVE, "200 basis points below and above the loan rate."),
    Parameter("loss_given_default", ILLUSTRATIVE, "40% and 100% of exposure."),
    Parameter("default_probability", ILLUSTRATIVE, "2%, 5%, and 10%. Not a measured default rate."),
)


@dataclass(frozen=True)
class BorrowerEvent:
    extension_months: int
    extra_interest_cents: int
    date_shift_months: int
    due_at_original_maturity_cents: int
    due_at_extended_maturity_cents: int


@dataclass(frozen=True)
class LenderEvent:
    interest_income_gained_cents: int
    funding_cost_cents: int
    net_effect_cents: int
    net_cost_cents: int
    present_value_difference_cents: Decimal
    expected_cost_per_loan_year_cents: Fraction
    break_even_delta_p: Fraction
    break_even_delta_p_per_loan_year: Fraction


def funding_brackets(loan_rate_bps: int) -> tuple[int, int]:
    """ILLUSTRATIVE cost-of-funds pair that brackets the loan rate."""
    if loan_rate_bps < 0:
        raise ValueError("loan rate cannot be negative")
    below = loan_rate_bps - _FUNDING_GAP_BPS
    if below < 0:
        below = 0
    return below, loan_rate_bps + _FUNDING_GAP_BPS


def present_value_cents(amount_cents: int, annual_rate_bps: int, months: int) -> Decimal:
    """One payment discounted at the loan's monthly rate.

    The monthly rate is annual basis points divided by 10,000 and then by 12,
    the same discount used for a single payment in the schedule present-value
    check. It is not a second interest calculation.
    """
    if amount_cents < 0 or annual_rate_bps < 0 or months < 0:
        raise ValueError("amount, rate, and months cannot be negative")
    monthly = Decimal(annual_rate_bps) / Decimal(10_000) / Decimal(12)
    return Decimal(amount_cents) / (Decimal(1) + monthly) ** months


def borrower_event(
    principal_cents: int,
    annual_rate_bps: int,
    term_months: int,
    shortfall: Fraction,
) -> BorrowerEvent:
    """Extra simple interest, the date shift, and the amount due after the grant."""
    granted = extension_months(shortfall)
    schedule = bullet_schedule(principal_cents, annual_rate_bps, term_months, granted)
    extra = schedule.extension_interest_cents
    return BorrowerEvent(
        extension_months=granted,
        extra_interest_cents=extra,
        date_shift_months=granted,
        due_at_original_maturity_cents=schedule.due_at_original_maturity_cents,
        due_at_extended_maturity_cents=schedule.due_at_extended_maturity_cents,
    )


def funding_cost_cents(principal_cents: int, cost_of_funds_bps: int, extension: int) -> int:
    """Simple interest on the principal for the extension, at the funding rate."""
    return simple_interest_cents(principal_cents, cost_of_funds_bps, extension)


def net_effect_cents(interest_income_cents: int, funding_cost: int) -> int:
    """Interest received minus the funding cost of the extra months."""
    return interest_income_cents - funding_cost


def break_even_delta_p(net_cost_cents: int, loss_given_default: Fraction, exposure_cents: int) -> Fraction:
    """Default-probability drop that offsets the net cost. Not a finding that it happens."""
    if loss_given_default <= 0 or loss_given_default > 1:
        raise ValueError("loss given default must be above 0 and at most 1")
    if exposure_cents <= 0:
        raise ValueError("exposure must be positive")
    return Fraction(net_cost_cents) / (loss_given_default * exposure_cents)


def better_off_only_if(delta_p: Fraction) -> str:
    """The threshold sentence. It does not say the default rate falls."""
    points = delta_p * 100
    return (
        "the lender is better off only if relief lowers default by at least "
        f"{points} percentage points"
    )


def lender_event(
    principal_cents: int,
    annual_rate_bps: int,
    term_months: int,
    shortfall: Fraction,
    cost_of_funds_bps: int,
    relief_frequency: Fraction,
    loss_given_default: Fraction,
) -> LenderEvent:
    """Income, funding, present value, expected cost, and the break-even drop."""
    if relief_frequency < 0:
        raise ValueError("relief frequency cannot be negative")
    if cost_of_funds_bps < 0:
        raise ValueError("cost of funds cannot be negative")
    borrower = borrower_event(principal_cents, annual_rate_bps, term_months, shortfall)
    income = borrower.extra_interest_cents
    funding = funding_cost_cents(principal_cents, cost_of_funds_bps, borrower.extension_months)
    effect = net_effect_cents(income, funding)
    cost = -effect
    baseline_pv = present_value_cents(
        borrower.due_at_original_maturity_cents, annual_rate_bps, term_months
    )
    extended_pv = present_value_cents(
        borrower.due_at_extended_maturity_cents,
        annual_rate_bps,
        term_months + borrower.extension_months,
    )
    per_event = break_even_delta_p(cost, loss_given_default, principal_cents)
    return LenderEvent(
        interest_income_gained_cents=income,
        funding_cost_cents=funding,
        net_effect_cents=effect,
        net_cost_cents=cost,
        present_value_difference_cents=extended_pv - baseline_pv,
        expected_cost_per_loan_year_cents=relief_frequency * cost,
        break_even_delta_p=per_event,
        break_even_delta_p_per_loan_year=relief_frequency * per_event,
    )


@dataclass(frozen=True)
class SensitivityRow:
    annual_rate_bps: int
    term_months: int
    shortfall: Fraction
    extension_months: int
    cost_of_funds_bps: int
    relief_frequency: Fraction
    loss_given_default: Fraction
    borrower: BorrowerEvent
    lender: LenderEvent


def sensitivity_rows() -> tuple[SensitivityRow, ...]:
    """The labelled grid. Share financed is recorded on the module and not a column."""
    rows = []
    for rate in (RATE_FROM_SOURCE_BPS, RATE_SENSITIVITY_BPS):
        for term in (TERM_EXAMPLE_MONTHS, TERM_NOTE_MONTHS):
            for shortfall in SHORTFALLS:
                for frequency in (FREQUENCY_LOWER, FREQUENCY_BASELINE, FREQUENCY_HIGHER):
                    for cost_of_funds in funding_brackets(rate):
                        for loss_given_default in LOSS_GIVEN_DEFAULT:
                            borrower = borrower_event(
                                EXAMPLE_PRINCIPAL_CENTS, rate, term, shortfall
                            )
                            lender = lender_event(
                                EXAMPLE_PRINCIPAL_CENTS,
                                rate,
                                term,
                                shortfall,
                                cost_of_funds,
                                frequency,
                                loss_given_default,
                            )
                            rows.append(
                                SensitivityRow(
                                    annual_rate_bps=rate,
                                    term_months=term,
                                    shortfall=shortfall,
                                    extension_months=borrower.extension_months,
                                    cost_of_funds_bps=cost_of_funds,
                                    relief_frequency=frequency,
                                    loss_given_default=loss_given_default,
                                    borrower=borrower,
                                    lender=lender,
                                )
                            )
    return tuple(rows)


def _threshold_sentence(delta_p: Fraction) -> str:
    points = (Decimal(delta_p.numerator) / Decimal(delta_p.denominator)) * Decimal(100)
    shown = points.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return (
        "The lender is better off only if relief lowers default by at least "
        f"{shown} percentage points. This is not a finding that it does."
    )


# ILLUSTRATIVE book. Not a lender's portfolio and not a count of farms.
EXAMPLE_BOOK_LOANS = 100

CORRELATION_NOTE = (
    "A rainfall trigger is a perfectly correlated event within a zone. "
    "Every loan in the book extends in the same month. "
    "ILLUSTRATIVE. This is not a finding that the lender can fund it."
)

# Gross of the interest the extension itself earns. Not the cash that misses the month.
CARRYING_COST_GROSS = (
    "funding cost of carrying the extension (gross, before extension interest)"
)

MAIN_CONSTRAINT = (
    "Cash that does not arrive in the original month is the lender's main constraint. "
    "The funding cost of carrying the extension is not that constraint."
)


@dataclass(frozen=True)
class PortfolioLiquidity:
    label: str
    loan_count: int
    extension_months: int
    cost_of_funds_bps: int
    principal_moved_cents: int
    interest_moved_cents: int
    amount_leaving_original_month_cents: int
    amount_due_at_extended_month_cents: int
    carrying_cost_name: str
    carrying_cost_gross_cents: int
    carrying_cost_share_of_book: Fraction
    extension_interest_earned_cents: int
    net_cost_cents: int
    maturing_book_cents: int
    cash_not_arriving_share_of_maturing_book: Fraction
    book_cents: int
    note: str
    main_constraint: str


def portfolio_liquidity(
    loan_count: int,
    principal_cents: int,
    annual_rate_bps: int,
    term_months: int,
    extension_months: int,
    cost_of_funds_bps: int,
) -> PortfolioLiquidity:
    """Cash that leaves the original maturity month when a whole zone extends together.

    The funding cost of carrying the extension (gross, before extension interest)
    is simple interest on the unpaid principal for the extension, at the
    cost-of-funds rate, times the number of loans. Extension interest earned is
    the extra interest on the same loans. Net cost is the carrying cost minus
    that interest. Neither one is the expected cost from a relief frequency.
    Cash that does not arrive in the original month is principal plus the
    original interest for the whole book. That amount, not the carrying cost,
    is the lender's main constraint. A zone either all extends, or none of it
    does. Every figure is ILLUSTRATIVE.
    """
    if loan_count <= 0:
        raise ValueError("loan count must be positive")
    if principal_cents < 0 or annual_rate_bps < 0 or term_months < 0:
        raise ValueError("principal, rate, and term cannot be negative")
    if extension_months < 0:
        raise ValueError("extension cannot be negative")
    if cost_of_funds_bps < 0:
        raise ValueError("cost of funds cannot be negative")
    schedule = bullet_schedule(principal_cents, annual_rate_bps, term_months, extension_months)
    term_interest = schedule.due_at_original_maturity_cents - principal_cents
    moves = extension_months > 0
    principal_moved = loan_count * principal_cents if moves else 0
    interest_moved = loan_count * term_interest if moves else 0
    leaving = loan_count * schedule.due_at_original_maturity_cents if moves else 0
    arriving = loan_count * schedule.due_at_extended_maturity_cents
    carrying = loan_count * funding_cost_cents(principal_cents, cost_of_funds_bps, extension_months)
    earned = loan_count * schedule.extension_interest_cents
    net = carrying - earned
    book = loan_count * principal_cents
    maturing = loan_count * schedule.due_at_original_maturity_cents
    share = Fraction(carrying, book) if book else Fraction(0)
    of_maturing = Fraction(leaving, maturing) if maturing else Fraction(0)
    return PortfolioLiquidity(
        label=ILLUSTRATIVE,
        loan_count=loan_count,
        extension_months=extension_months,
        cost_of_funds_bps=cost_of_funds_bps,
        principal_moved_cents=principal_moved,
        interest_moved_cents=interest_moved,
        amount_leaving_original_month_cents=leaving,
        amount_due_at_extended_month_cents=arriving,
        carrying_cost_name=CARRYING_COST_GROSS,
        carrying_cost_gross_cents=carrying,
        carrying_cost_share_of_book=share,
        extension_interest_earned_cents=earned,
        net_cost_cents=net,
        maturing_book_cents=maturing,
        cash_not_arriving_share_of_maturing_book=of_maturing,
        book_cents=book,
        note=CORRELATION_NOTE,
        main_constraint=MAIN_CONSTRAINT,
    )


def illustrative_break_even() -> list[dict]:
    """Break-even rows for the example loan. Every row is ILLUSTRATIVE."""
    rows = []
    for shortfall in SHORTFALLS:
        for cost_of_funds in funding_brackets(RATE_FROM_SOURCE_BPS):
            for loss_given_default in LOSS_GIVEN_DEFAULT:
                borrower = borrower_event(
                    EXAMPLE_PRINCIPAL_CENTS, RATE_FROM_SOURCE_BPS, TERM_EXAMPLE_MONTHS, shortfall
                )
                lender = lender_event(
                    EXAMPLE_PRINCIPAL_CENTS,
                    RATE_FROM_SOURCE_BPS,
                    TERM_EXAMPLE_MONTHS,
                    shortfall,
                    cost_of_funds,
                    FREQUENCY_BASELINE,
                    loss_given_default,
                )
                rows.append(
                    {
                        "label": ILLUSTRATIVE,
                        "shortfall": str(shortfall),
                        "extension_months": borrower.extension_months,
                        "cost_of_funds_bps": cost_of_funds,
                        "loss_given_default": str(loss_given_default),
                        "relief_frequency": str(FREQUENCY_BASELINE),
                        "net_cost_cents": lender.net_cost_cents,
                        "per_event": _threshold_sentence(lender.break_even_delta_p),
                        "per_loan_year": _threshold_sentence(lender.break_even_delta_p_per_loan_year),
                    }
                )
    return rows
