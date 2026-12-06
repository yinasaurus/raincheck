"""Integer-tenths tiers. 5.00% and 10.00% are inclusive of the 2-month band."""

from policy.tenths import extension_months_from_tenths, shortfall_bps

TRIGGER = 13_630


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
    # The next tenth that clears 10.00% is 1,001 bps, so 3 months.
    assert shortfall_bps(TRIGGER, TRIGGER - 1_365) == 1_001
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 1_365) == 3


def test_on_the_line_is_no_extension_and_one_tenth_below_is_one_month():
    assert extension_months_from_tenths(TRIGGER, TRIGGER) == 0
    assert extension_months_from_tenths(TRIGGER, TRIGGER + 1) == 0
    assert shortfall_bps(TRIGGER, TRIGGER - 1) == 0
    assert extension_months_from_tenths(TRIGGER, TRIGGER - 1) == 1


def test_the_cap_stays_at_three_months():
    assert extension_months_from_tenths(TRIGGER, 0) == 3
