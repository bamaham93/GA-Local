import logging
from io import BytesIO

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from pypdf import PageObject, PdfReader, PdfWriter, Transformation
from reportlab.lib.colors import black, red, white
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from .buildsheet_native import draw_native_page, is_native
from .buildsheet_style import (
    STROKE_KEY,
    TEXT_STYLE_KEYS,
    draw_underline,
    font_name,
)
from .buildsheet_text import render_dynamic_text
from .models import Shed

logger = logging.getLogger(__name__)

# NOTE: These coordinate dictionaries are in ORIGINAL scale (2478x3228)
# They will be translated to letter size (612x792) by the Buildsheet class
item_x_values = {
    "siding": 877,
    "trim": 1001,
    "shutters": 1125,
    "doors": 1250,
    "window_trim": 1375,
}

color_y_values = {
    # Painted colors (T1-11)
    "Avoc": 2455,
    "BRed": 2385,
    "Black": 2315,
    "BSkin": 2245,
    "BuSla": 2175,
    "Brown": 2110,
    "LGray": 2045,
    "Clay": 1972,
    "DGray": 1905,
    "IrOre": 1830,
    "NWhi": 1760,
    "SStne": 1695,
    "TGree": 1625,
    "Blue": 1555,
    "Whi": 1485,
    # Vinyl-only colors
    # Note: Y-coordinates continue the same ~70px spacing pattern.
    # These positions may need adjustment for optimal visual layout on vinyl buildsheets.
    "beig": 1415,
    "Khaki": 1345,
    "aivory": 1275,
    "pwheat": 1205,
    "clinen": 1135,
    "slate": 1065,
    "hgray": 995,
    "sblue": 925,
    "sgreen": 855,
}

# LEGACY: This dictionary is kept for backward compatibility but is no longer used.
# The actual coordinates are defined in the Buildsheet.option_coords_painted class attribute.
option_coords_painted = {
    "NED": (345, 1135),
    "PT Floor": (200, 1405),
    "X-Skid": (200, 1325),
    "Diamond Plate Sill": (200, 1265),
    "Gable": (270, 975),
    "Side": (390, 975),
    "Both": (510, 975),
}

# Canonical option mapping notes:
# - Bubble names in the mapping values must match keys in Buildsheet.option_coords_painted.
# - Option codes are normalized to uppercase before OPTION_CODE_TO_FORM_KEY lookup.
# - When adding options: add/update the code and/or name mapping here, add the bubble
#   key to Buildsheet.option_coords_painted when needed, and cover the change with tests.
OPTION_CODE_TO_FORM_KEY = {
    # --- doors (map to style-only bubbles on the sheet) ---
    "SONED3": "New England Door",  # 3' Deluxe Door
    "SONEDD4": "New England Door",  # 4' Deluxe Double Doors
    "SODDD5": "New England Door",  # 5' Deluxe Double Door
    "SONEDDD6": "New England Door",  # 6' Deluxe Double Door
    "SOD36X76": "Standard Door",  # 3' Prehung Door W/o Window
    "SOD5": "Standard Door",  # 5' Prehung Door W/o Window
    "SOD6": "Standard Door",  # 6' Prehung Door W/o
    "SODD3": "Standard Door",  # 3' Dutch Door  (no special bubble on this form)
    # --- dormers ---
    # "SOTD": "Shed Dormer",           # Transom Dormer (uncomment only if that’s the right bubble)
    # name-based mapping for Country Dormer is below
    # --- floor / joist options ---
    "SOTF": "PT Floor",
    "SO12OC": "J12",
    "SO8OC": "J8",
    "SOJ12": "J12",
    "SOJ8": "J8",
    "SOJ12OC": "J12",
    "SOJ8OC": "J8",
    # --- vents ---
    "SODGV": "Deluxe Vent - Half Moon",  # Deluxe Gable Vent - Half Moon
    "SOGV": "Garden Gable Vent",  # Deluxe Garden Gable Vent
    "SPOGV": "Gable Vent",
    "SORV": "Ridge Vent",
    "SORVENT": "Roll Vent",
    # --- cupolas ---
    "SOC21": "Medium Cupola",
    "SOC25": "Large Cupola",
    # --- kit ---
    "SOBOS": "KIT",
    # --- windows (sizes & misc) ---
    "SOW1827": "18x27 Windows",
    "SOW1836": "18x36 Windows",
    "SOW2436": "24x36 Windows",  # screenshot title says 24x26, code says 2436 → treat as 24x36
    "SOW2447": "Other Windows",  # 24x47 w/ Transom → treat as “Other Windows” bubble
    "SOW3036": "30x36 Windows",
    "SOOW": "Other Windows",  # Octagon Window → “Other Windows”
    # --- NEW: Wall Raise System ---
    # These are mutually exclusive options that replace the old 6"/12"/18"/24" system
    # The actual height increment varies by shed model
    # Note: coordinates not yet defined in option_coords_painted; uncomment when ready:
    # "SORW": "Wall Raise",
    # "SOERW": "Extra Wall Raise",
    # --- not rendered on this sheet (skip): siding types, raised wall heights, vinyl shutters, window box
}

# Optional name→bubble fallback (only where codes are unavailable)
OPTION_NAME_TO_FORM_KEY = {
    "country dormer": "Country Dormer",
    # Add more name → bubble pairs here as needed (keep lowercased keys)
}


def validate_option_mapping_keys() -> list[str]:
    """Return mapped form keys that do not exist in Buildsheet.option_coords_painted."""
    mapped_keys = set(OPTION_CODE_TO_FORM_KEY.values()) | set(
        OPTION_NAME_TO_FORM_KEY.values()
    )
    valid_keys = set(Buildsheet.option_coords_painted.keys())
    return sorted(key for key in mapped_keys if key not in valid_keys)


def legacy_element_key_for_option(option) -> str | None:
    """Resolve the pre-direct-selection buildsheet element for an option."""
    configured_key = (getattr(option, "buildsheet_element_key", "") or "").strip()
    if configured_key:
        return configured_key

    code = (getattr(option, "code", "") or "").strip().upper()
    if code and code in OPTION_CODE_TO_FORM_KEY:
        return OPTION_CODE_TO_FORM_KEY[code]

    name = (
        (getattr(option, "name", None) or getattr(option, "title", None) or "")
        .strip()
        .lower()
    )
    return OPTION_NAME_TO_FORM_KEY.get(name) if name else None


def draw_color(color, item):
    """
    :param color: e.g. white, avocado, or black
    :param item: e.g. siding, trim, or shutters
    :return: x y coordinates

    Converts names of colors and items into coordinates to draw in the table.
    """
    # print("X Value: ", item_x_values[item])
    # print("Y Value", color_y_values[color])
    return item_x_values[item], color_y_values[color]


class Buildsheet:
    """
    Generates PDF buildsheets for painted sheds.

    Coordinate System:
    - Original buildsheet image: 2478 x 3228 points (custom size)
    - Target PDF output: 612 x 792 points (8.5" x 11" letter size)
    - All coordinates in option_coords_painted are in ORIGINAL scale
    - translate_coords() method converts to target scale automatically

    Wall Raise System:
    - NEW: SORW (Wall Raise) and SOERW (Extra Wall Raise) - mutually exclusive
    - LEGACY: 6"/12"/18"/24" options - kept for backward compatibility
    - Actual height increments are model-dependent and handled in pricing system
    """

    # Original buildsheet image dimensions
    ORIGINAL_WIDTH = 2478
    ORIGINAL_HEIGHT = 3228

    # Target PDF output dimensions (8.5" x 11" letter size)
    TARGET_WIDTH = 612  # 8.5 inches * 72 points/inch
    TARGET_HEIGHT = 792  # 11 inches * 72 points/inch

    # Default element dimensions used when a legacy 2-element [x, y] entry or a
    # dict with missing w/h is encountered.  Match the most common option bubble
    # size in option_coords_painted.
    DEFAULT_ELEMENT_WIDTH = 150
    DEFAULT_ELEMENT_HEIGHT = 75
    COLOR_BOX_WIDTH = 120
    COLOR_BOX_HEIGHT = 70

    # Debug visualization constants
    DEBUG_DOT_RADIUS = 6  # Radius for debug dots in original scale

    # Layout-editor anchors for shed metadata text/boxes rendered directly in
    # generate().  These are represented as normal layout elements so users can
    # reposition them in the visual editor.
    SHED_ATTRIBUTE_LAYOUT_ELEMENTS = {
        "attr_load_number": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1420,
            "y": 3025,
            "w": 240,
            "h": 75,
            "text": "",
        },
        "attr_order_date": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1900,
            "y": 3025,
            "w": 240,
            "h": 75,
            "text": "",
        },
        "attr_pickup_date": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1175,
            "y": 2930,
            "w": 240,
            "h": 75,
            "text": "",
        },
        "attr_serial": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1825,
            "y": 2925,
            "w": 360,
            "h": 100,
            "text": "",
        },
        "attr_customer_code": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1175,
            "y": 2760,
            "w": 300,
            "h": 90,
            "text": "",
        },
        "attr_size": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1175,
            "y": 2680,
            "w": 300,
            "h": 90,
            "text": "",
        },
        "attr_reviewer_1": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1700,
            "y": 2840,
            "w": 180,
            "h": 70,
            "text": "",
        },
        "attr_reviewer_2": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 2175,
            "y": 2840,
            "w": 180,
            "h": 70,
            "text": "",
        },
        "attr_serial_whiteout": {
            "type": "box",
            "anchor": "bottom_left",
            "x": 1802,
            "y": 2922,
            "w": 500,
            "h": 75,
            "text": "",
        },
    }

    option_coords_painted = {
        "MBarn": (230, 2650, 225, 65),
        "CC": (205, 2590, 200, 65),
        "CGar": (220, 2590, 200, 100),
        "AFram": (200, 2530, 175, 65),
        "AGar": (200, 2530, 175, 65),
        "Quak": (185, 2475, 150, 65),
        "DBarn": (185, 2365, 150, 65),
        "DBGar": (185, 2365, 150, 65),
        "Class": (185, 2310, 150, 65),
        "ClassGar": (185, 2310, 150, 65),
        "Prov": (200, 2255, 200, 65),
        "M": (200, 2200, 200, 65),
        "DWGar": (220, 2150, 250, 65),
        "stu": (),
        "NED": (240, 2000, 400, 125),
        "New England Door": (240, 2000, 400, 125),
        "Std Floor": (220, 1585, 200, 75),
        "PT Floor": (220, 1510, 200, 75),
        # "Side": (390, 975, 80, 30),
        "J12": (240, 1425, 325, 75),  # Joists 12 inches on-center
        "J8": (240, 1350, 325, 75),  # Joists 8 inches on-center
        "metal_corners": (785, 1267, 150, 75),
        "perma_corners": (1060, 1267, 150, 75),
        "ned_corners": (1333, 1267, 150, 75),
        "DBla": (2120, 2380, 150, 65),
        "DBro": (2180, 2230, 260, 65),
        "CGray": (2200, 2615, 290, 65),
        "DGray": (2160, 2540, 200, 65),
        "Gree": (2120, 2305, 200, 65),
        "WWood": (2200, 2150, 290, 75),
        "Cedar": (2125, 2460, 175, 65),
        "Raised Panel Door": (2150, 1305, 250, 75),
        "Standard Door": (2150, 1365, 250, 75),
        "KIT": (240, 1800, 400, 150),
        "Country Dormer": (260, 840, 300, 100),
        "Deluxe Vent - Half Moon": (1800, 1780, 300, 100),
        "Gable Vent": (1800, 1870, 300, 100),
        "Garden Gable Vent": (1800, 1700, 300, 100),
        "Ridge Vent": (1800, 1620, 300, 100),
        "Roll Vent": (1800, 1540, 300, 100),
        "Medium Cupola": (1800, 2610, 250, 100),
        "Large Cupola": (1800, 2540, 250, 100),
        "Other Windows": (1785, 950, 150, 75),
        "18x27 Windows": (1775, 1120, 150, 75),
        "18x36 Windows": (1775, 1040, 150, 75),
        "24x36 Windows": (1940, 1120, 150, 75),
        "30x36 Windows": (1940, 1040, 150, 75),
        # TODO: Add coordinates when new buildsheet image arrives
        # These will be positioned near the old "Raise Wall" box location
        # "Wall Raise": (x, y, width, height),  # Coordinates TBD
        # "Extra Wall Raise": (x, y, width, height),  # Coordinates TBD
    }

    @classmethod
    def default_layout_elements(cls) -> dict:
        """
        Return all default layout elements exposed in the visual editor.

        Includes:
        - option bubbles from option_coords_painted
        - shed-attribute anchors (serial/date/reviewer fields, etc.)
        - color grid anchors for columns/items and color rows

        Returns a dict in the layout editor schema:
        ``{name: {"type", "x", "y", "w", "h", "text"}}``.
        """
        result = {}

        for name, coords in cls.option_coords_painted.items():
            if coords:  # skip empty-tuple stubs
                result[name] = cls._normalise_element(coords)

        for name, elem in cls.SHED_ATTRIBUTE_LAYOUT_ELEMENTS.items():
            result[name] = cls._normalise_element(elem)

        for item, x in item_x_values.items():
            result[f"attr_color_column_{item}"] = cls._normalise_element(
                {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": x,
                    "y": 2455,
                    "w": cls.COLOR_BOX_WIDTH,
                    "h": cls.COLOR_BOX_HEIGHT,
                    "text": "",
                }
            )
        for color, y in color_y_values.items():
            result[f"attr_color_row_{color}"] = cls._normalise_element(
                {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": item_x_values["siding"],
                    "y": y,
                    "w": cls.COLOR_BOX_WIDTH,
                    "h": cls.COLOR_BOX_HEIGHT,
                    "text": "",
                }
            )

        return result

    def __init__(self, shed: Shed, layout=None, show_layout_bounds: bool = False):
        self.shed = shed
        self.default_order_date = None  # printed only when the shed has no order date
        self.buffer = BytesIO()
        self._layout = layout  # optional BuildsheetLayout instance
        # Show helper bounds (attribute boxes / color boxes) when requested.
        # Normal buildsheet generation keeps these hidden so only content renders.
        self.show_layout_bounds = show_layout_bounds
        self.background_pdf_path = None
        self.native_layout = (
            layout.layout_data
            if layout and is_native(getattr(layout, "layout_data", None))
            else None
        )
        if self.native_layout is not None:
            return

        # If the layout provides a custom background image, use it; otherwise
        # fall back to the bundled default.
        if layout and getattr(layout, "background_pdf", None):
            self.background_pdf_path = layout.background_pdf.path
            self.img = None
        elif layout and layout.background_image:
            self.img = ImageReader(layout.background_image.path)
        else:
            self.image_path = (
                settings.BASE_DIR
                / "inventory"
                / "T1-11 Build Sheet - Lantz_page-0001.jpg"
            )
            self.img = ImageReader(self.image_path)

        # Calculate scale factors for coordinate translation
        # Note: Different X and Y scale factors will distort the aspect ratio.
        # This is intentional to fit the original 2478x3228 image onto 612x792 letter size.
        # The background image and all elements are stretched to fill the page.
        self.scale_x = self.TARGET_WIDTH / self.ORIGINAL_WIDTH
        self.scale_y = self.TARGET_HEIGHT / self.ORIGINAL_HEIGHT

        # Build the effective element-position map:
        # If a layout is provided, merge its positions on top of the class defaults.
        # Elements in the layout override the defaults; new elements are added.
        if layout:
            merged = self.default_layout_elements()
            self._uses_direct_option_selection = any(
                isinstance(elem, dict) and "shed_option_ids" in elem
                for elem in (layout.layout_data or {}).values()
            )
            if layout.layout_data:
                for name, elem in layout.layout_data.items():
                    if elem:
                        merged[name] = self._normalise_named_element(name, elem)
            self._effective_elements = merged
            self._option_element_keys = {
                option_id: name
                for name, elem in merged.items()
                if isinstance(elem, dict)
                for option_id in elem.get("shed_option_ids", [])
            }
        else:
            self._effective_elements = None  # use class attribute directly
            self._option_element_keys = {}
            self._uses_direct_option_selection = False

    def _resolve_anchor_xy(self, key: str, fallback_x: int, fallback_y: int):
        if self._effective_elements is not None:
            elem = self._effective_elements.get(key)
            if isinstance(elem, dict):
                return elem.get("x", fallback_x), elem.get("y", fallback_y)
        return fallback_x, fallback_y

    def _resolve_anchor_xywh(
        self,
        key: str,
        fallback_x: int,
        fallback_y: int,
        fallback_w: int,
        fallback_h: int,
    ):
        if self._effective_elements is not None:
            elem = self._effective_elements.get(key)
            if isinstance(elem, dict):
                return (
                    elem.get("x", fallback_x),
                    elem.get("y", fallback_y),
                    elem.get("w", fallback_w),
                    elem.get("h", fallback_h),
                )
        return fallback_x, fallback_y, fallback_w, fallback_h

    def get_color_coords(self, color: str, item: str):
        """
        Resolve color-grid coordinates, honoring layout-editor overrides.

        Args:
            color: Shed color enum value key (for example ``"Whi"``).
            item: Color column key (one of ``siding``, ``trim``, ``shutters``,
                ``doors``, or ``window_trim``).

        Returns:
            Tuple ``(x, y)`` in original buildsheet coordinate space.
        """
        if self._effective_elements is not None:
            elem = self.get_color_box_element(color, item)
            return elem["x"], elem["y"]
        return draw_color(color, item)

    def get_color_box_element(self, color: str, item: str) -> dict:
        """
        Return the actual box drawn for a part/color selection.

        The editor stores color layout controls as independent part columns and
        color rows.  The top color row is represented by the column boxes
        themselves; lower rows are intersections: x/width from the part column
        and y/height from the color row.
        """
        cell_key = f"attr_color_cell_{item}_{color}"
        if self._effective_elements is not None:
            explicit = self._effective_elements.get(cell_key)
            if isinstance(explicit, dict):
                return explicit

            col = self._effective_elements.get(f"attr_color_column_{item}", {})
            row = self._effective_elements.get(f"attr_color_row_{color}", {})
            if not isinstance(col, dict):
                col = {}
            if not isinstance(row, dict):
                row = {}
            first_color = next(iter(color_y_values))
            if color == first_color:
                return {
                    "type": "box",
                    "anchor": "bottom_left",
                    "x": col.get("x", item_x_values[item]),
                    "y": col.get("y", color_y_values[color]),
                    "w": col.get("w", self.COLOR_BOX_WIDTH),
                    "h": col.get("h", self.COLOR_BOX_HEIGHT),
                    "text": "",
                }
            elem = {
                "type": "box",
                "anchor": "bottom_left",
                "x": col.get("x", item_x_values[item]),
                "y": row.get("y", color_y_values[color]),
                "w": col.get("w", self.COLOR_BOX_WIDTH),
                "h": row.get("h", self.COLOR_BOX_HEIGHT),
                "text": "",
            }
            return elem

        x, y = draw_color(color, item)
        return {
            "type": "box",
            "anchor": "bottom_left",
            "x": x,
            "y": y,
            "w": self.COLOR_BOX_WIDTH,
            "h": self.COLOR_BOX_HEIGHT,
            "text": "",
        }

    def translate_coords(self, x, y, width=None, height=None):
        """
        Translate coordinates from original buildsheet size to target letter size.

        Args:
            x: Original x coordinate
            y: Original y coordinate
            width: Optional width to scale
            height: Optional height to scale

        Returns:
            Tuple of (scaled_x, scaled_y) or (scaled_x, scaled_y, scaled_width, scaled_height)
        """
        scaled_x = x * self.scale_x
        scaled_y = y * self.scale_y

        if width is not None and height is not None:
            scaled_width = width * self.scale_x
            scaled_height = height * self.scale_y
            return (scaled_x, scaled_y, scaled_width, scaled_height)

        return (scaled_x, scaled_y)

    def has_option_code(self, code: str) -> bool:
        return self.shed.option_links.filter(option__code__iexact=code).exists()

    def has_option_name(self, name: str) -> bool:
        return self.shed.option_links.filter(option__name__iexact=name).exists()

    @classmethod
    def _normalise_element(cls, raw) -> dict:
        """
        Accept either the legacy list format ``[x, y, w, h]`` or the new dict
        format ``{type, anchor, x, y, w, h, text}`` and always return the dict form.
        """
        if isinstance(raw, (list, tuple)):
            coords = list(raw)
            x, y = coords[0], coords[1]
            w = coords[2] if len(coords) > 2 else cls.DEFAULT_ELEMENT_WIDTH
            h = coords[3] if len(coords) > 3 else cls.DEFAULT_ELEMENT_HEIGHT
            return {
                "type": "circle",
                "anchor": "center",
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "text": "",
            }
        if isinstance(raw, dict):
            result = {
                "type": raw.get("type", "circle"),
                "anchor": raw.get("anchor", "center"),
                "x": raw.get("x", 0),
                "y": raw.get("y", 0),
                "w": raw.get("w", cls.DEFAULT_ELEMENT_WIDTH),
                "h": raw.get("h", cls.DEFAULT_ELEMENT_HEIGHT),
                "text": raw.get("text", ""),
            }
            for key in (*TEXT_STYLE_KEYS, STROKE_KEY):
                if key in raw:
                    result[key] = raw[key]
            if "shed_option_ids" in raw:
                option_ids = raw.get("shed_option_ids")
                if not isinstance(option_ids, (list, tuple)):
                    option_ids = []
                result["shed_option_ids"] = sorted(
                    {
                        int(option_id)
                        for option_id in option_ids
                        if str(option_id).isdigit() and int(option_id) > 0
                    }
                )
            return result
        return {
            "type": "circle",
            "anchor": "center",
            "x": 0,
            "y": 0,
            "w": cls.DEFAULT_ELEMENT_WIDTH,
            "h": cls.DEFAULT_ELEMENT_HEIGHT,
            "text": "",
        }

    @classmethod
    def _normalise_named_element(cls, name: str, raw) -> dict:
        elem = cls._normalise_element(raw)
        if name.startswith("attr_"):
            if elem.get("type") == "circle":
                elem["type"] = "box"
            if not (isinstance(raw, dict) and raw.get("anchor")):
                elem["anchor"] = "bottom_left"
        return elem

    def draw_element(self, c, elem: dict, force: bool = False) -> None:
        """
        Draw a single element on the canvas using its typed descriptor.

        Supported types:
          - ``circle``: ellipse outline (the original behaviour)
          - ``box``:    rectangle outline
          - ``text``:   string drawn at the element's anchor point

        Args:
            force: When True, draw box elements even if ``show_layout_bounds``
                is False.  Pass ``force=True`` from ``circle_option`` so that
                an option whose stored type happens to be ``"box"`` is always
                rendered when the option is selected.
        """
        x = elem.get("x", 0)
        y = elem.get("y", 0)
        w = elem.get("w", 150)
        h = elem.get("h", 75)
        elem_type = elem.get("type", "circle")
        anchor = elem.get("anchor", "center")
        text = elem.get("text", "")

        scaled_x, scaled_y, scaled_w, scaled_h = self.translate_coords(x, y, w, h)

        c.saveState()
        try:
            self._draw_typed_element(
                c,
                elem,
                force,
                elem_type,
                anchor,
                text,
                scaled_x,
                scaled_y,
                scaled_w,
                scaled_h,
            )
        finally:
            c.restoreState()

    def _draw_typed_element(
        self,
        c,
        elem,
        force,
        elem_type,
        anchor,
        text,
        scaled_x,
        scaled_y,
        scaled_w,
        scaled_h,
    ):
        c.setStrokeColor(black)
        # Stored widths are physical points; the default scales with the page.
        c.setLineWidth(elem.get(STROKE_KEY, 10 * self.scale_x))

        if elem_type == "floorplan":
            from .buildsheet_floorplan import draw_floorplan

            draw_floorplan(c, self.element_rect_bounds(elem), self.shed)
        elif elem_type == "box":
            if not self.show_layout_bounds and not force:
                return
            x1, y1, scaled_w, scaled_h = self.element_rect_bounds(elem)
            c.rect(x1, y1, scaled_w, scaled_h)
        elif elem_type == "text":
            text = render_dynamic_text(text, self.shed)
            if not text.strip():
                return
            # Font size: scale with element height, clamp to a readable range.
            # 0.7 factor: approximately 70% of the element height as cap-height.
            # Range 6–24 pt keeps text legible without overflowing small elements.
            font_size = max(6, min(int(scaled_h * 0.7), 24))
            font = font_name(elem.get("bold", True), elem.get("italic", False))
            c.setFont(font, font_size)
            c.setFillColor(black)
            if anchor == "bottom_left":
                c.drawString(scaled_x, scaled_y, text)
                start, baseline = scaled_x, scaled_y
            else:
                baseline = scaled_y - font_size / 2
                c.drawCentredString(scaled_x, baseline, text)
                start = scaled_x - stringWidth(text, font, font_size) / 2
            if elem.get("underline", False):
                draw_underline(c, text, start, baseline, font, font_size, black)
        else:
            # Default: circle / ellipse
            if anchor == "bottom_left":
                x1 = scaled_x
                y1 = scaled_y
                x2 = scaled_x + scaled_w
                y2 = scaled_y + scaled_h
            else:
                x1 = scaled_x - scaled_w / 2
                y1 = scaled_y - scaled_h / 2
                x2 = scaled_x + scaled_w / 2
                y2 = scaled_y + scaled_h / 2
            c.ellipse(x1, y1, x2, y2)

    def element_rect_bounds(self, elem: dict) -> tuple[float, float, float, float]:
        """Return ReportLab rectangle bounds for a layout element."""
        x = elem.get("x", 0)
        y = elem.get("y", 0)
        w = elem.get("w", self.DEFAULT_ELEMENT_WIDTH)
        h = elem.get("h", self.DEFAULT_ELEMENT_HEIGHT)
        anchor = elem.get("anchor", "center")
        scaled_x, scaled_y, scaled_w, scaled_h = self.translate_coords(x, y, w, h)
        if anchor == "bottom_left":
            return scaled_x, scaled_y, scaled_w, scaled_h
        return scaled_x - scaled_w / 2, scaled_y - scaled_h / 2, scaled_w, scaled_h

    def _draw_attribute(self, c, key, default_xy, text, size, bold=False):
        """Print a shed field at its layout anchor using that anchor's style."""
        elem = (self._effective_elements or {}).get(key) or {}
        x, y = self.translate_coords(*self._resolve_anchor_xy(key, *default_xy))
        font = font_name(elem.get("bold", bold), elem.get("italic", False))
        size *= self.scale_x
        c.setFont(font, size)
        c.drawString(x, y, text)
        if elem.get("underline", False):
            draw_underline(c, text, x, y, font, size, black)

    def circle_option(self, c, item):
        # Prefer the per-instance merged map (set when a BuildsheetLayout is active),
        # otherwise fall back to the class-level defaults.
        if self._effective_elements is not None:
            data = self._effective_elements.get(item)
            if not data:
                logger.warning(f"[Buildsheet] Missing coordinates for: {item}")
                return
            # Values in _effective_elements are already normalised dicts.
            # force=True ensures the option is always rendered even if its stored
            # type is "box" (which would otherwise be hidden when show_layout_bounds
            # is False).
            self.draw_element(c, data, force=True)
        else:
            data = self.option_coords_painted.get(item)
            if not data:
                logger.warning(f"[Buildsheet] Missing coordinates for: {item}")
                return
            elem = self._normalise_element(data)
            self.draw_element(c, elem, force=True)

    def draw_static_layout_elements(self, c) -> None:
        """
        Draw layout-defined ``box`` and ``text`` elements that are always rendered
        on the PDF (they are not tied to a specific option).  ``circle`` elements
        are drawn only when the corresponding option is active (via circle_option).

        All entries in ``_effective_elements`` are already normalised dicts when this
        method is called; no further normalisation is needed.
        """
        if not self._effective_elements:
            return
        if self.show_layout_bounds:
            self.draw_color_layout_bounds(c)
        for name, elem in self._effective_elements.items():
            if name.startswith("attr_color_column_") or name.startswith(
                "attr_color_row_"
            ):
                continue
            # elem is already a normalised dict (built in __init__)
            if not isinstance(elem, dict):
                continue
            elem_type = elem.get("type")
            if elem_type in {"text", "floorplan"} or (
                elem_type == "box" and self.show_layout_bounds
            ):
                self.draw_element(c, elem)

    def draw_color_layout_bounds(self, c) -> None:
        """Draw the same color cells that selected shed colors use."""
        for item in item_x_values:
            for color in color_y_values:
                self.draw_element(
                    c, self.get_color_box_element(color, item), force=True
                )

    def draw_color_selection(self, c, color: str, item: str) -> None:
        x, y, w, h = self.element_rect_bounds(self.get_color_box_element(color, item))
        c.setFillColor(black)
        c.rect(x, y, w, h, 0, 1)

    def circle_options_from_related(self, c):
        """
        Look at shed.options (QuerySet or iterable). For each option,
        circle the matching bubble using the admin-configured buildsheet element
        first, then historical code/name fallbacks.
        """
        opts = getattr(self.shed, "options", None)
        if not opts:
            return

        # Accept QuerySet (.all()) or plain iterables
        try:
            iterable = opts.all() if hasattr(opts, "all") else opts
        except Exception:
            iterable = []

        marked_keys = set()
        for opt in iterable:
            logger.debug("[Buildsheet] option row: %r %r", opt.code, opt.name)
            key = self._option_element_keys.get(opt.pk)
            if not key and not self._uses_direct_option_selection:
                key = legacy_element_key_for_option(opt)

            if key and key not in marked_keys:
                self.circle_option(c, key)
                marked_keys.add(key)
            elif not key:
                logger.debug(
                    "[Buildsheet] No direct or legacy bubble mapping for option: "
                    "id=%r, code=%r, name=%r",
                    opt.pk,
                    getattr(opt, "code", None),
                    getattr(opt, "name", None),
                )

    def draw_options_page(self, c):
        """
        Draw page 2: Options list for invoice verification.
        """
        shed = self.shed
        page_height = self.TARGET_HEIGHT

        # Header - positioned with proper margin from top
        c.setFont("Helvetica-Bold", 40)
        c.drawString(0.75 * inch, page_height - 3.5 * inch, "Shed Options List")

        # Shed info - with increased spacing to prevent overlap
        shed_font = 28
        c.setFont("Helvetica", shed_font)
        y_pos = page_height - 5.0 * inch
        line_h = 0.5 * inch  # Increased line height for better spacing
        c.drawString(0.75 * inch, y_pos, f"Serial: {shed.serial}")
        y_pos -= line_h
        c.drawString(
            0.75 * inch,
            y_pos,
            f"Size: {shed.width}x{shed.length} {shed.get_style_display()}",
        )
        y_pos -= line_h
        c.drawString(0.75 * inch, y_pos, f"Customer: {shed.customer_code or 'N/A'}")

        # Table header - with proper spacing after shed info
        y_pos -= 0.75 * inch  # Increased spacing before table header
        header_font = 26
        c.setFont("Helvetica-Bold", header_font)
        # align header X positions with the data columns below
        c.drawString(0.75 * inch, y_pos, "Qty")
        c.drawString(1.5 * inch, y_pos, "Code")
        c.drawString(3.25 * inch, y_pos, "Option")

        # Draw line under header
        y_pos -= 0.28 * inch
        c.setLineWidth(1.5)
        c.line(0.75 * inch, y_pos, 7.75 * inch, y_pos)

        # Options list
        y_pos -= 0.5 * inch
        option_font = 24
        c.setFont("Helvetica", option_font)
        # vertical spacing between rows (use inches to match other offsets)
        row_spacing = 0.42 * inch

        # Get all options for this shed
        option_assignments = shed.option_links.select_related("option").order_by(
            "option__name"
        )

        if not option_assignments.exists():
            c.drawString(1.5 * inch, y_pos, "No options applied to this shed.")
        else:
            for assignment in option_assignments:
                # Check if we need a new page
                if y_pos < 1 * inch:
                    c.showPage()
                    # keep the same sizing on new page
                    c.setFont("Helvetica", option_font)
                    y_pos = page_height - 1 * inch

                # Draw quantity
                c.drawString(0.75 * inch, y_pos, str(assignment.quantity))

                # Draw code (if available)
                if assignment.option.code:
                    c.drawString(1.5 * inch, y_pos, assignment.option.code)

                # Draw option name
                option_name = assignment.option.name
                if len(option_name) > 50:
                    option_name = option_name[:47] + "..."
                c.drawString(3.25 * inch, y_pos, option_name)

                # Draw note (if available)
                extra_for_note = 0
                if assignment.note:
                    extra_for_note = 0.28 * inch
                    c.setFont("Helvetica-Oblique", max(10, int(option_font * 0.45)))
                    note_text = assignment.note
                    if len(note_text) > 65:
                        note_text = note_text[:62] + "..."
                    # draw the note below the main row text
                    c.drawString(
                        3.25 * inch, y_pos - (0.22 * inch), f"  Note: {note_text}"
                    )
                    c.setFont("Helvetica", option_font)

                # advance by row_spacing plus any extra space for a note
                y_pos -= row_spacing + extra_for_note

        # Footer with date/time
        c.setFont("Helvetica-Oblique", 10)
        generated_time = timezone.localtime().strftime("%Y-%m-%d %H:%M")
        c.drawString(0.75 * inch, 0.5 * inch, f"Generated: {generated_time}")

    def generate(self):
        shed = self.shed

        shed = get_object_or_404(
            Shed.objects.prefetch_related("option_links__option"), pk=shed.pk
        )

        shed.order_date = shed.order_date or self.default_order_date
        self.shed = shed

        c = canvas.Canvas(self.buffer, pagesize=(self.TARGET_WIDTH, self.TARGET_HEIGHT))
        if self.native_layout is not None:
            draw_native_page(c, self.native_layout, shed)
            c.showPage()
            self.draw_options_page(c)
            c.save()
            self.buffer.seek(0)
            return self.buffer

        if self.img is not None:
            c.drawImage(
                self.img, 0, 0, width=self.TARGET_WIDTH, height=self.TARGET_HEIGHT
            )

        # Debug where we're trying to circle
        # self.debug_dot(c, 240, 2000, label="NED")
        # self.debug_dot(c, 230, 2650, label="PMB")
        # self.debug_dot(c, 220, 2590, label="Cape Cod")
        # self.debug_dot(c, 200, 2530, label="A-Frame")
        # self.debug_dot(c, 200, 2475, label="Quaker")
        # self.debug_dot(c, 190, 2365, label="DHB")
        # self.debug_dot(c, 190, 2310, label="Classic")
        # self.debug_dot(c, 220, 2200, label="Monterey")
        # self.debug_dot(c, 240, 2150, label="DWG")
        # self.debug_dot(c, 240, 1425, label="J12")
        # self.debug_dot(c, 240, 1350, label="J8")
        # self.debug_dot(c, 1333, 1267, label="NED_Corners")
        # self.debug_dot(c, 2200, 2610, label="Char Gray")
        # self.debug_dot(c, 2160, 2540, label="Dual Gray")
        # self.debug_dot(c, 2125, 2460, label="Cedar")
        # self.debug_dot(c, 2120, 2380, label="Dual Black")
        # self.debug_dot(c, 2120, 2305, label="Green")
        # self.debug_dot(c, 2160, 2230, label="Dual Brown")
        # self.debug_dot(c, 2200, 2150, label="Weatherwood")
        # self.debug_dot(c, 2180, 2060, label="Tarpaper")
        # self.debug_dot(c, 2150, 1870, label="sor4")
        # self.debug_dot(c, 2150, 1780, label="sor5")
        # self.debug_dot(c, 2150, 1695, label="sor6")
        # self.debug_dot(c, 2180, 1620, label="sor8")
        # self.debug_dot(c, 2180, 1135, label="ned_door")

        # self.debug_dot(c, 240, 1800, label="KIT")
        # self.debug_dot(c, 210, 1500, label="PT Floor")
        # self.debug_dot(c, 210, 1425, label="12OC")
        # self.debug_dot(c, 210, 1350, label="8OC")
        # self.debug_dot(c, 210, 1270, label="X-Skid")
        # self.debug_dot(c, 240, 1200, label="Diamond Plate Sill")
        #
        # self.debug_dot(c, 260, 1005, label="Reverse Gable Dormer")
        # self.debug_dot(c, 260, 925, label="Shed Dormer")
        # self.debug_dot(c, 400, 925, label="Shed Dormer Windows Qty")
        # self.debug_dot(c, 260, 840, label="Country Dormer")
        # self.debug_dot(c, 450, 840, label="Country Dormer Window Quantity")
        # self.debug_dot(c, 260, 750, label="Country Dormer with Doors")
        # self.debug_dot(c, 500, 750, label="Country Dormer with Doors Window Qty")
        #
        # self.debug_dot(c, 1050, 1270, label="Perma Corners")
        # self.debug_dot(c, 985, 1040, label="Louvered Shutter Style")
        # self.debug_dot(c, 1380, 1040, label="Raised Panel Shutter Style")
        #
        # self.debug_dot(c, 1075, 925, label="Flower Box Text")
        #
        # self.debug_dot(c, 1125, 820, label="Shelf")
        # self.debug_dot(c, 1400, 820, label="Loft")
        #
        # self.debug_dot(c, 1800, 2610, label="Medium Cupola")
        # self.debug_dot(c, 1800, 2540, label="Large Cupola")
        # self.debug_dot(c, 1800, 2460, label="Cupola - Copper Roof")
        # self.debug_dot(c, 1800, 2380, label="Cupola Clear Coat")
        #
        # self.debug_dot(c, 1750, 2210, label="Eagle Weather Vane")
        # self.debug_dot(c, 1750, 2140, label="Horse Weather Vane")
        # self.debug_dot(c, 1750, 2070, label="Rooster Weather Vane")
        #
        # self.debug_dot(c, 1800, 1870, label="Gable Vent")
        # self.debug_dot(c, 1800, 1780, label="Deluxe Vent - Half Moon")
        # self.debug_dot(c, 1800, 1700, label="Garden Gable Vent")
        # self.debug_dot(c, 1800, 1620, label="Ridge Vent")
        # self.debug_dot(c, 1800, 1540, label="Roll Vent")
        #
        # self.debug_dot(c, 2150, 1870, label="SOR4")
        # self.debug_dot(c, 2150, 1780, label="SOR5")
        # self.debug_dot(c, 2150, 1700, label="SOR6")
        # self.debug_dot(c, 2200, 1620, label="SOR8")
        #
        # self.debug_dot(c, 1775, 1350, label="White Windows")
        # self.debug_dot(c, 1775, 1270, label="Brown Windows")
        # self.debug_dot(c, 1775, 1200, label="Black Windows")
        #
        # self.debug_dot(c, 1775, 1120, label="18x27 Windows")
        # self.debug_dot(c, 1940, 1120, label="24x36 Windows")
        # self.debug_dot(c, 1775, 1040, label="18x36 Windows")
        # self.debug_dot(c, 1940, 1040, label="30x36 Windows")
        # self.debug_dot(c, 1785, 950, label="Other Windows")
        #
        # self.debug_dot(c, 2150, 1365, label="Standard Door")
        # self.debug_dot(c, 2300, 1365, label="No X")
        #
        # self.debug_dot(c, 2150, 1305, label="Raised Panel Door")
        # # self.debug_dot(c, 2150, 1245, label="Standard Door")
        # self.debug_dot(c, 2140, 1245, label="4L Door")
        # self.debug_dot(c, 2280, 1245, label="9L Door")
        # self.debug_dot(c, 2140, 1185, label="11L Door")
        # self.debug_dot(c, 2280, 1185, label="15L Door")
        # self.debug_dot(c, 2150, 1120, label="NED Door")
        # # self.debug_dot(c, 2150, 1060, label="6L Door")
        # self.debug_dot(c, 2220, 1080, label="TWID")
        # self.debug_dot(c, 2220, 1020, label="TWAD")
        # self.debug_dot(c, 2120, 960, label="TAD")
        # self.debug_dot(c, 2230, 900, label="12In Deco Hinge")
        #
        # self.debug_dot(c, 1800, 670, label="Garage Door Height")
        # self.debug_dot(c, 1900, 670, label="Garage Door Width")
        #
        # self.debug_dot(c, 1850, 520, label="Garage Door 45")
        # self.debug_dot(c, 1850, 445, label="Garage Door Square")
        #
        # self.debug_dot(c, 1850, 300, label="Garage Door Standard")
        # self.debug_dot(c, 1850, 220, label="Garage Door Advantage")
        # self.debug_dot(c, 1850, 160, label="Garage Door Homestead")
        #
        # self.debug_dot(c, 2200, 680, label="Garage Door Arctic White")
        # self.debug_dot(c, 2200, 610, label="Garage Door Almond")
        # self.debug_dot(c, 2150, 550, label="Garage Door Barn Red")
        # self.debug_dot(c, 2150, 490, label="Garage Door Black")
        # self.debug_dot(c, 2175, 430, label="Garage Door Sandstone")
        # self.debug_dot(c, 2215, 370, label="Garage Door Deep Brown")
        #
        # self.debug_dot(c, 2150, 210, label="Garage Door Window Style Text")
        # self.debug_dot(c, 2150, 140, label="Garage Door No Windows")

        # === Circle all debug points shown above (placement check) ===
        # for key in [
        #     "KIT",
        #     "PT Floor", "12OC", "8OC", "X-Skid", "Diamond Plate Sill",
        #     "Reverse Gable Dormer", "Shed Dormer", "Shed Dormer Windows Qty",
        #     "Country Dormer", "Country Dormer Window Quantity",
        #     "Country Dormer with Doors", "Country Dormer with Doors Window Qty",
        #     "Perma Corners",
        #     "Louvered Shutter Style", "Raised Panel Shutter Style",
        #     "Flower Box Text",
        #     "Shelf", "Loft",
        #     "Medium Cupola", "Large Cupola", "Cupola - Copper Roof", "Cupola Clear Coat",
        #     "Eagle Weather Vane", "Horse Weather Vane", "Rooster Weather Vane",
        #     "Gable Vent", "Deluxe Vent - Half Moon", "Garden Gable Vent", "Ridge Vent", "Roll Vent",
        #     "SOR4", "SOR5", "SOR6", "SOR8",
        #     "White Windows", "Brown Windows", "Black Windows",
        #     "18x27 Windows", "24x36 Windows", "18x36 Windows", "30x36 Windows", "Other Windows",
        #     "Standard Door", "No X", "Raised Panel Door",
        #     "4L Door", "9L Door", "11L Door", "15L Door",
        #     "NED Door", "TWID", "TWAD", "TAD", "12In Deco Hinge",
        #     "Garage Door Height", "Garage Door Width",
        #     "Garage Door 45", "Garage Door Square",
        #     "Garage Door Standard", "Garage Door Advantage", "Garage Door Homestead",
        #     "Garage Door Arctic White", "Garage Door Almond", "Garage Door Barn Red",
        #     "Garage Door Black", "Garage Door Sandstone", "Garage Door Deep Brown",
        #     "Garage Door Window Style Text", "Garage Door No Windows",
        # ]:
        #     self.circle_option(c, key)

        if shed.load:
            self._draw_attribute(
                c, "attr_load_number", (1420, 3025), f"{shed.load.load_number}", 50
            )

        if shed.order_date:
            self._draw_attribute(
                c,
                "attr_order_date",
                (1900, 3025),
                shed.order_date.strftime("%m/%d/%Y"),
                50,
            )

        c.setFillColor(white)
        ax, ay, aw, ah = self._resolve_anchor_xywh(
            "attr_serial_whiteout", 1802, 2922, 500, 75
        )
        x, y, w, h = self.translate_coords(ax, ay, aw, ah)
        c.rect(x, y, w, h, 0, 1)
        c.setFillColor(black)

        if shed.pickup_date:
            self._draw_attribute(
                c,
                "attr_pickup_date",
                (1175, 2930),
                shed.pickup_date.strftime("%m/%d/%Y"),
                50,
            )

        for key, default_xy, text in (
            ("attr_serial", (1825, 2925), shed.serial),
            ("attr_customer_code", (1175, 2760), shed.customer_code or ""),
            ("attr_size", (1175, 2680), f"{shed.width}x{shed.length}"),
        ):
            self._draw_attribute(c, key, default_xy, text, 75, bold=True)

        for key, default_xy, text in (
            ("attr_reviewer_1", (1700, 2840), shed.reviewer_1_initials),
            ("attr_reviewer_2", (2175, 2840), shed.reviewer_2_initials),
        ):
            if text:
                self._draw_attribute(c, key, default_xy, f"{text}", 50)

        # --- Color Selections ---
        if shed.siding_color and shed.siding_color != Shed.Color.CUSTOM:
            self.draw_color_selection(c, shed.siding_color, "siding")
        if shed.trim_color and shed.trim_color != Shed.Color.CUSTOM:
            self.draw_color_selection(c, shed.trim_color, "trim")
        if shed.shutter_color and shed.shutter_color != Shed.Color.CUSTOM:
            self.draw_color_selection(c, shed.shutter_color, "shutters")
        if shed.door_color and shed.door_color != Shed.Color.CUSTOM:
            self.draw_color_selection(c, shed.door_color, "doors")
        if shed.window_trim_color and shed.window_trim_color != Shed.Color.CUSTOM:
            self.draw_color_selection(c, shed.window_trim_color, "window_trim")

        # --- Option Circles ---
        if shed.NED:
            self.circle_option(c, "NED")
            self.circle_option(c, "ned_corners")

        # Assumes Standard Floor
        # self.circle_option(c, "Std Floor")
        # self.circle_option(c, "PT Floor")
        # self.circle_option(c, "J12")
        # self.circle_option(c, "J8")

        if self.has_option_code("SOTF"):
            logger.debug("Hurray!")

        logger.debug("has_option_code SOTF: %s", self.has_option_code("SOTF"))

        # Shed Style Selection
        self.circle_option(c, shed.style)
        if shed.roofing_color != Shed.RoofingColor.CUSTOM:
            self.circle_option(c, shed.roofing_color)

        # Circle bubbles from related Option objects (by code/name)
        self.circle_options_from_related(c)

        # Draw static layout elements (box / text) that are always visible
        self.draw_static_layout_elements(c)

        # if shed.door_location:
        #     self.circle_option(c, shed.door_location.capitalize())

        # End page 1 (buildsheet image)
        c.showPage()

        # Add page 2 with options list for invoice verification
        self.draw_options_page(c)

        c.save()
        self.buffer.seek(0)
        if self.background_pdf_path:
            return self._merge_pdf_background()
        return self.buffer

    def _merge_pdf_background(self):
        """
        Use the uploaded PDF's first page as the generated buildsheet background,
        then merge this instance's ReportLab overlay on top. The final output is
        normalized to the same letter-sized page used by the legacy generator.
        """
        try:
            background_reader = PdfReader(self.background_pdf_path)
            overlay_reader = PdfReader(self.buffer)
            writer = PdfWriter()

            background_page = background_reader.pages[0]
            overlay_page = overlay_reader.pages[0]
            output_page = PageObject.create_blank_page(
                width=self.TARGET_WIDTH,
                height=self.TARGET_HEIGHT,
            )

            bg_width = float(background_page.mediabox.width) or self.TARGET_WIDTH
            bg_height = float(background_page.mediabox.height) or self.TARGET_HEIGHT
            transform = Transformation().scale(
                self.TARGET_WIDTH / bg_width,
                self.TARGET_HEIGHT / bg_height,
            )
            output_page.merge_transformed_page(background_page, transform)
            output_page.merge_page(overlay_page)
            writer.add_page(output_page)

            for page in overlay_reader.pages[1:]:
                writer.add_page(page)

            merged = BytesIO()
            writer.write(merged)
            merged.seek(0)
            return merged
        except Exception:
            logger.exception(
                "[Buildsheet] Failed to merge uploaded PDF background; returning overlay only."
            )
            self.buffer.seek(0)
            return self.buffer

    def debug_dot(self, c, x, y, color=red, label=""):
        """
        Draw a debug dot at the specified coordinates.
        Coordinates are in ORIGINAL scale and will be translated automatically.
        """
        # Translate coordinates to target scale
        scaled_x, scaled_y = self.translate_coords(x, y)
        scaled_radius = self.DEBUG_DOT_RADIUS * self.scale_x

        c.setFillColor(color)
        c.circle(scaled_x, scaled_y, scaled_radius, fill=True)
        if label:
            c.setFillColor(black)
            c.setFont("Helvetica", 10 * self.scale_x)
            offset_x = 8 * self.scale_x
            offset_y = 3 * self.scale_y
            c.drawString(scaled_x + offset_x, scaled_y - offset_y, label)


def format_dates(date):
    formatted_date = date.strftime("%m/%d/%Y")
    return formatted_date
