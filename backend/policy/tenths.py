"""Tier months from integer tenths of a millimetre.

shortfall_bps = (trigger - observed) * 10,000 / trigger, floored.
Bands match docs/v2_decisions.txt item 6: under 5% is 1 month, 5% through 10%
inclusive is 2 months, over 10% is 3 months. The cap is 3. A season that is
not strictly below the trigger gets no months. This module does not send a
transaction and it does not read a model score.
"""
from __future__ import annotations

# 5.00% and 10.00%, in basis points of the trigger.
_FIVE_PERCENT_BPS = 500
_TEN_PERCENT_BPS = 1_000
_CAP_MONTHS = 3


def shortfall_bps(trigger_tenths: int, observed_tenths: int) -> int:
    if trigger_tenths <= 0:
        raise ValueError("trigger must be positive")
    if observed_tenths < 0:
        raise ValueError("observed rainfall cannot be negative")
    return (trigger_tenths - observed_tenths) * 10_000 // trigger_tenths


def extension_months_from_tenths(trigger_tenths: int, observed_tenths: int) -> int:
    """Months to extend. Zero unless observed rainfall is strictly below the trigger."""
    if observed_tenths >= trigger_tenths:
        return 0
    gap = shortfall_bps(trigger_tenths, observed_tenths)
    if gap < _FIVE_PERCENT_BPS:
        months = 1
    elif gap <= _TEN_PERCENT_BPS:
        months = 2
    else:
        months = 3
    return min(months, _CAP_MONTHS)
