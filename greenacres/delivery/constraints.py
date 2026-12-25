"""
Load planning constraints and spacing rules for trailer packing.

These values define the physical constraints for the step-deck trailer
and can be easily adjusted as needed.
"""

# Shed-specific constraints
NED_EAVES_INCHES = 7  # Per side (14" total for items with NED flag)

# Not measured yet, so the planner allows none and Load Review says so. Set this once
# Signature eaves are measured. One load can have its own figure in the meantime.
SIGNATURE_EAVES_INCHES = None

# Load item spacing requirements (in inches)
CLAMP_LENGTH_INCHES = 6  # Space required for clamping apparatus
MARGIN_BETWEEN_SHEDS_INCHES = 6  # Space between consecutive items on same deck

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
