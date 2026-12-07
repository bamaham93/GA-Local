"""
Load planning constraints and spacing rules for trailer packing.

These values define the physical constraints for the step-deck trailer
and can be easily adjusted as needed.
"""

# Shed-specific constraints
NED_EAVES_INCHES = 7  # Per side (14" total for items with NED flag)

# Load item spacing requirements (in inches)
CLAMP_LENGTH_INCHES = 6  # Space required for clamping apparatus
MARGIN_BETWEEN_SHEDS_INCHES = 6  # Space between consecutive items on same deck

# Deck height clearances (in feet, for reference/documentation)
# Lower deck: 34" from ground
# Top deck: 54" from ground
# These are informational; actual height constraints are managed per-load

__all__ = [
    "NED_EAVES_INCHES",
    "CLAMP_LENGTH_INCHES",
    "MARGIN_BETWEEN_SHEDS_INCHES",
]

