"""
Load planning constraints and spacing rules for trailer packing.

These values define the physical constraints for the step-deck trailer
and can be easily adjusted as needed.
"""

# Shed-specific constraints
NED_EAVES_INCHES = 7  # Per side (14" total for items with NED flag)

# Per side. Measured at 5.5 in from the nominal size to the edge of the shingles (Green
# Acres, December 2026). Allowances are whole inches, so this rounds up.
SIGNATURE_EAVES_INCHES = 6

# Load item spacing requirements (in inches)
CLAMP_LENGTH_INCHES = 6  # Space required for clamping apparatus
# Clear space kept around every part of a shed: ahead, behind, above and below. One load
# can plan a different gap, but Load Review flags anything smaller than this.
MARGIN_BETWEEN_SHEDS_INCHES = 6

# Deck height clearances measured from ground to deck surface, in inches.
LOWER_DECK_HEIGHT_INCHES = 34
TOP_DECK_HEIGHT_INCHES = 54

# A kit ships in pieces, at most about 5 ft tall and often 2 ft less (Green Acres,
# December 2026). A height entered for one serial number still wins.
KIT_HEIGHT_INCHES = 60

__all__ = [
    "KIT_HEIGHT_INCHES",
    "NED_EAVES_INCHES",
    "SIGNATURE_EAVES_INCHES",
    "LOWER_DECK_HEIGHT_INCHES",
    "TOP_DECK_HEIGHT_INCHES",
    "CLAMP_LENGTH_INCHES",
    "MARGIN_BETWEEN_SHEDS_INCHES",
]
