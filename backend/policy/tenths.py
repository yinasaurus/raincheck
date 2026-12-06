"""Tier months from integer tenths of a millimetre.

The tier compares the shortfall with 5% and 10% by cross-multiplication, so a
value just above a cut is not pulled onto the cut by flooring. Over 10% means
(trigger - observed) * 10 > trigger. At least 5% means (trigger - observed) * 20
>= trigger. Bands match docs/v2_decisions.txt item 6: under 5% is 1 month, 5%
through 10% inclusive is 2 months, over 10% is 3 months. The cap is 3. A season
that is not strictly below the trigger gets no months.

shortfall_bps floors (trigger - observed) * 10,000 / trigger. That figure is for
the displayed percentage only. It is not an input to the tier.

This module does not send a transaction and it does not read a model score.
"""
from __future__ import annotations

_CAP_MONTHS = 3


def shortfall_bps(trigger_tenths: int, observed_tenths: int) -> int:
    """Floored basis points of the trigger, for display. Not used to pick a tier."""
    if trigger_tenths <= 0:
        raise ValueError("trigger must be positive")
    if observed_tenths < 0:
        raise ValueError("observed rainfall cannot be negative")
    return (trigger_tenths - observed_tenths) * 10_000 // trigger_tenths


def extension_months_from_tenths(trigger_tenths: int, observed_tenths: int) -> int:
    """Months to extend. Zero unless observed rainfall is strictly below the trigger."""
    if trigger_tenths <= 0:
        raise ValueError("trigger must be positive")
    if observed_tenths < 0:
        raise ValueError("observed rainfall cannot be negative")
    if observed_tenths >= trigger_tenths:
        return 0
    short = trigger_tenths - observed_tenths
    if short * 10 > trigger_tenths:
        months = 3
    elif short * 20 >= trigger_tenths:
        months = 2
    else:
        months = 1
    return min(months, _CAP_MONTHS)
