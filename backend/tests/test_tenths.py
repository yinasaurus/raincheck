"""Integer-tenths tiers. 5.00% and 10.00% are inclusive of the 2-month band."""

from app.v2_routes import V2_TRIGGER_TENTHS, tier_for_observed
from policy.tenths import extension_months_from_tenths, shortfall_bps

TRIGGER = 13_630


def _expected_tier(trigger: int, observed: int) -> int:
    """Exact bands, written here and not imported from the policy.

    Over 10% means (trigger - observed) * 10 > trigger.
    At least 5% means (trigger - observed) * 20 >= trigger.
    """
    if observed >= trigger:
        return 0
    short = trigger - observed
    if short * 10 > trigger:
        return 3
    if short * 20 >= trigger:
        return 2
    return 1


def test_exact_five_and_ten_percent_are_the_middle_tier():
    # 682 tenths short of 13,630 floors to 500 bps, which is 5.00%.
    assert shortfall_bps(TRIGGER, TRIGGER - 682) == 500
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 682) == 2
    # One tenth less floors to 499 bps, under 5%, so 1 month.
    assert shortfall_bps(TRIGGER, TRIGGER - 681) == 499
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 681) == 1
    # 1,363 tenths short floors to 1,000 bps, which is 10.00%.
    assert shortfall_bps(TRIGGER, TRIGGER - 1_363) == 1_000
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 1_363) == 2
    # 1,364 tenths short is 13,640 / 13,630, just over 10%. The floored
    # percentage is still 1,000 bps. The tier follows the exact comparison.
    assert shortfall_bps(TRIGGER, TRIGGER - 1_364) == 1_000
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 1_364) == 3
    # One tenth further, the floored percentage itself is 1,001 bps.
    assert shortfall_bps(TRIGGER, TRIGGER - 1_365) == 1_001
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 1_365) == 3


def test_on_the_line_is_no_extension_and_one_tenth_below_is_one_month():
    assert extension_months_from_tenths(TRIGGER, TRIGGER) == 0
    assert extension_months_from_tenths(TRIGGER, TRIGGER + 1) == 0
    assert shortfall_bps(TRIGGER, TRIGGER - 1) == 0
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 1) == 1


def test_the_cap_stays_at_three_months():
    assert extension_months_from_tenths(TRIGGER, 0) == 3


def test_every_observed_tenth_matches_the_exact_band():
    assert V2_TRIGGER_TENTHS == TRIGGER
    mismatches = []
    for observed in range(0, TRIGGER):
        expected = _expected_tier(TRIGGER, observed)
        from_policy = extension_months_from_tenths(TRIGGER, observed)
        from_route = tier_for_observed(observed)
        if from_policy != expected or from_route != expected:
            mismatches.append(
                {
                    "observed": observed,
                    "expected": expected,
                    "policy": from_policy,
                    "route": from_route,
                }
            )
    assert mismatches == []
