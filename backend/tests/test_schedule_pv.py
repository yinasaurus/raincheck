"""Present value of a relieved annuity at the contract rate.

Relief is supposed to reshape timing only. Discounted at the loan's own monthly
rate, the relief payments and the baseline payments should therefore match,
within a few cents of rounding, and the principal parts should sum to the
amount borrowed. This file does not change the schedule.
"""
from datetime import date
from decimal import Decimal

from chain.schedule import Relief, build_schedule

START = date(2027, 1, 31)
# A few cents. The schedule rounds each interest and each installment.
TOLERANCE_CENTS = Decimal(5)

# principal cents, annual rate bps, term months, reliefs
CASES = [
    ("example 100,000 at 12% for 24 months, 30% cut from month 4", 10_000_000, 1200, 24, [Relief("REDUCTION", 3000, 4)]),
    ("same loan, 2-month deferral from month 4", 10_000_000, 1200, 24, [Relief("DEFERRAL", 2, 4)]),
    ("same loan, 20% cut then a 1-month deferral", 10_000_000, 1200, 24, [Relief("REDUCTION", 2000, 3), Relief("DEFERRAL", 1, 12)]),
    ("same loan, 100% cut for 2 months", 10_000_000, 1200, 24, [Relief("REDUCTION", 10_000, 2, window=2)]),
    ("same loan, 50% cut on the last installment", 10_000_000, 1200, 24, [Relief("REDUCTION", 5000, 24)]),
    ("zero interest, 30% cut from month 2", 120_000, 0, 12, [Relief("REDUCTION", 3000, 2)]),
    ("50,000 at 8% for 6 months, 2-month deferral", 5_000_000, 800, 6, [Relief("DEFERRAL", 2, 2)]),
    ("250,000 at 18% for 36 months, 40% cut for 3 months", 25_000_000, 1800, 36, [Relief("REDUCTION", 4000, 6)]),
    ("odd rate 9.99% for 10 months, deferral then a cut", 1_000_001, 999, 10, [Relief("DEFERRAL", 1, 2), Relief("REDUCTION", 1500, 6, window=2)]),
]


def present_value_cents(rows, annual_rate_bps: int) -> Decimal:
    monthly = Decimal(annual_rate_bps) / Decimal(10_000) / Decimal(12)
    total = Decimal(0)
    for row in rows:
        total += Decimal(row.payment_cents) / (Decimal(1) + monthly) ** row.month
    return total


def test_relief_present_value_matches_baseline_and_principal_is_repaid():
    failures = []
    for name, principal, rate, term, reliefs in CASES:
        baseline = build_schedule(principal, rate, term, START)
        relieved = build_schedule(principal, rate, term, START, reliefs)
        principal_gap = sum(row.principal_cents for row in relieved) - principal
        baseline_pv = present_value_cents(baseline, rate)
        relieved_pv = present_value_cents(relieved, rate)
        pv_gap = relieved_pv - baseline_pv
        if principal_gap != 0 or abs(pv_gap) > TOLERANCE_CENTS:
            failures.append(
                f"{name}: principal gap {principal_gap} cents, "
                f"present-value gap {pv_gap:.4f} cents "
                f"(baseline {baseline_pv:.4f}, relief {relieved_pv:.4f})"
            )
    assert not failures, "present value or principal diverged beyond a few cents:\n" + "\n".join(failures)
