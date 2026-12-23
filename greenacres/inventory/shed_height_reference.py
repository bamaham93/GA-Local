"""Where the load planner's starting shed heights come from (issue #684).

Peak heights in inches, skids included, from the Green Acres 2024 Marietta shed
catalog. They are starting values until Lantz publishes or confirms its own peaks.
A height entered for one serial number, or edited under Shed heights & alerts,
always wins.

Lantz 2026 wall heights and roof pitches live in the Designer
(``static/shed_designer/settings.js`` and ``shed.js``) and are not changed here.
"""

CATALOG_2024 = "Green Acres 2024 Marietta catalog"

CATALOG_PEAKS = {
    "AFram": {"8": 105, "10": 111, "12": 114},
    "CC": {"8": 116, "10": 123, "12": 129},
    "Class": {"8": 124, "10": 131, "12": 134},
    "Prov": {"8": 116, "10": 123, "12": 129},
    "M": {"8": 116, "10": 123, "12": 129},
    "Quak": {"8": 114, "10": 121},
    "DBarn": {"8": 120, "10": 126, "12": 129},
    "MBarn": {"8": 90, "10": 96, "12": 99},
    "AGar": {"12": 126},
    "CGar": {"12": 129},
    "DBGar": {"12": 129},
    "DWGar": {"24": 137},
}
# The catalog has no peak for these widths. Each borrows a listed one: 6 wide uses
# 8 wide, which is taller; 14 wide uses 12 wide, so it is at least that tall.
STAND_INS = {"6": "8", "14": "12"}


def starting_peaks():
    """(style, width) -> inches, for widths that differ from the style's default."""
    peaks = {}
    for style, widths in CATALOG_PEAKS.items():
        if style.endswith("Gar"):
            continue  # one listed width, already the style default
        for width, inches in widths.items():
            peaks[style, width] = inches
        for width, source in STAND_INS.items():
            if source in widths:
                peaks[style, width] = widths[source]
    return peaks
