"""Shed colors as shown in tables: the name, on the shade saved in the 3D Designer.

The Designer's color manager is the only source of shades, so changing one there
changes every table without a code change.
"""

from greenacres.designer_colors import HEX, PART_FIELDS, chosen_color, palette_payload

BLACK, WHITE = "#000000", "#ffffff"


def saved_shades():
    """Shade by color ID, e.g. ``paint:BuSla``; None where none has been set."""
    return {row["id"]: row["hex"] for row in palette_payload()["colors"]}


def _luminance(shade):
    channels = [int(shade[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def text_color(shade):
    """Black or white, whichever has the higher WCAG contrast on the shade."""
    luminance = _luminance(shade)
    on_white = 1.05 / (luminance + 0.05)
    on_black = (luminance + 0.05) / 0.05
    return BLACK if on_black >= on_white else WHITE


def color_swatch(shed, part, shades):
    """Name, background and text color for a shed's siding, trim or roof.

    The background is blank when no shade is known: a stand-in color would look
    like a real one.
    """
    field = PART_FIELDS[part]
    value = getattr(shed, field) or ""
    # Some Color labels carry a stray leading space (" Burnished Slate").
    name = str(getattr(shed, f"get_{field}_display")() or "").strip()
    if value == "custom":
        prefix = field.removesuffix("_color")
        paint = getattr(shed, f"{prefix}_custom_paint_name") or getattr(
            shed, f"{prefix}_custom_paint_code"
        )
        if paint:
            name = f"{name}: {paint}"
        design = getattr(shed, "designer_creation", None)
        shade = chosen_color(design.configuration, part) if design else ""
        shade = shade if HEX.fullmatch(shade) else None
    else:
        group = "roof" if part == "roof" else "paint"
        shade = shades.get(f"{group}:{value}")
    return {
        "name": name,
        "background": shade or "",
        "text": text_color(shade) if shade else "",
    }
