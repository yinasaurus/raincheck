"""Default relief policy for a seasonal bullet loan.

Every value below is a DESIGN CHOICE, not fitted to data, and unvalidated.
The tier boundaries and the month counts cite docs/v2_decisions.txt item 6.
This module is not read by the demo or the contract.
"""
from fractions import Fraction

# DESIGN CHOICE, not fitted. Shortfall at or below zero is not a shortfall.
# docs/v2_decisions.txt item 6.
ZERO_SHORTFALL = Fraction(0)

# DESIGN CHOICE, not fitted. docs/v2_decisions.txt item 6.
# 0 < severity < 5% is the low band. 5% itself belongs to the middle band.
LOW_BAND_EXCLUSIVE_END = Fraction(5, 100)

# DESIGN CHOICE, not fitted. docs/v2_decisions.txt item 6.
# 5% <= severity <= 10% is the middle band. Above 10% is the high band.
MID_BAND_INCLUSIVE_END = Fraction(10, 100)

# DESIGN CHOICE, not fitted. docs/v2_decisions.txt item 6.
LOW_EXTENSION_MONTHS = 1
MID_EXTENSION_MONTHS = 2
HIGH_EXTENSION_MONTHS = 3

# DESIGN CHOICE, not fitted. docs/v2_decisions.txt item 6.
# Total maturity extension on one loan, across every grant, cannot pass this.
CAP_MONTHS = 3

# DESIGN CHOICE, not fitted. docs/v2_decisions.txt item 6.
# A grant adds no penalty and no fee.
PENALTY_CENTS = 0
FEE_CENTS = 0
