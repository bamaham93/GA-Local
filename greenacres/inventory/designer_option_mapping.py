"""Shared, explicit translation between Designer features and the option catalog.

Verified EBMS codes take priority over explicit uncoded mappings and legacy
name aliases. Never infer a product from a partial name or an arbitrary database ID.
"""

import re
from collections import defaultdict

# Shed doors, as opposed to garage doors. Sizes are in geometry-spec.js.
DOOR_KINDS = ("single", "double5", "double6", "double8")

OPENINGS = {
    "win18x36": ("18 × 36 window", {"type": "win18x36"}),
    "win18x27": ("18 × 27 window", {"type": "win18x27"}),
    "win24x36": ("24 × 36 window", {"type": "win24x36"}),
    "win30x36": ("30 × 36 window", {"type": "win30x36"}),
    "win24x47": ("24 × 47 window with transom", {"type": "win24x47"}),
    "single": ("3 ft single door", {"type": "single"}),
    "double5": ("5 ft double door", {"type": "double5"}),
    "double6": ("6 ft double door", {"type": "double6"}),
    "double8": ("8 ft double door", {"type": "double8"}),
    "garage": ("9 × 7 standard garage door", {"type": "garage"}),
}

# Deluxe wood doors have different EBMS products from standard doors.
for _kind in DOOR_KINDS:
    _label, _spec = OPENINGS[_kind]
    OPENINGS[f"ned.{_kind}"] = (f"Deluxe {_label}", _spec)

# Exactly the combinations offered by openings.js. These must have an explicit
# matching catalog row; don't translate fiberglass into a wood door.
for _kind, _hangs in (
    ("single", ("slab", "ph76", "ph80")),
    ("double5", ("slab", "ph76")),
    ("double6", ("slab", "ph80")),
):
    for _lite in ("standard", "4lite", "6lite", "9lite", "11lite", "15lite"):
        if _lite == "15lite" and _kind == "double5":
            continue
        for _hung in _hangs:
            if _kind == "double5" and _hung == "ph76" and _lite != "standard":
                continue  # SOD5 is only sold without glass.
            _hang_label = {
                "slab": "slab",
                "ph76": "pre-hung 76 in",
                "ph80": "pre-hung 80 in",
            }[_hung]
            OPENINGS[f"{_kind}.fiberglass.{_lite}.{_hung}"] = (
                f"{OPENINGS[_kind][0]} — fiberglass, "
                f"{'6-panel' if _lite == 'standard' else _lite.replace('lite', '-lite')}, "
                f"{_hang_label}",
                {"type": _kind, "finish": "fiberglass", "lite": _lite, "hung": _hung},
            )

# Lantz 2026, p. 33. Use Green Acres style IDs. Only actual, unambiguous
# catalog matches are published. No guessed product codes for other variants.
DORMERS_REQUIRE_DELUXE = True
PEAK_STYLES = ("cape-cod", "classic", "monterey", "cape-cod-garage", "classic-garage")
DORMERS = {
    "transom": (
        "Transom Dormer",
        (*PEAK_STYLES, "dutch-barn", "dutch-barn-garage", "double-wide-garage"),
    ),
    "country": ("Country Dormer", PEAK_STYLES),
    "frontier": ("Frontier Dormer", ("classic",)),
    "country_doors": ("Country Dormer with Doors", PEAK_STYLES),
    "reverse_gable": ("Reverse Gable Dormer", PEAK_STYLES),
}

SETTINGS = {
    **{f"dormer_{key}": (label, "dormer", key) for key, (label, _) in DORMERS.items()},
    "ridge_vent": ("Ridge vent", "vents.ridge", True),
    "treated_floor": ("Pressure-treated floor", "flooring", "treated"),
    "loft": ("Storage loft (legacy; choose a size)", "interior", "loft"),
    "loft_4": ("4 ft loft", "interior", "loft4"),
    "loft_4_2x6": ("4 ft loft, 2×6 joists", "interior", "loft4_2x6"),
    "loft_6": ("6 ft loft", "interior", "loft6"),
    "loft_6_2x4": ("6 ft loft, 2×4 joists", "interior", "loft6_2x4"),
    "workbench": ("Workbench", "interior", "workbench"),
    "shutters": ("Shutters", "shutters", True),
    "window_trim": ("Miratec window trim", "windowTrim", True),
    "ned_window_trim": (
        "New England window trim (Signature sheds)",
        "windowTrim",
        True,
    ),
    "porch": ("Front porch", "porch", True),
    "build_on_site": ("Build on site", "buildOnSite", True),
    "gable_painted": ("Painted shed gable vent", "vents.gable", "painted"),
    "gable_vinyl": ("Vinyl shed gable vent", "vents.gable", "vinyl"),
    "gable_deluxe": ("Deluxe gable vent", "vents.gable", "deluxe"),
    "gable_garden": ("Garden gable vent", "vents.gable", "garden"),
    "cupola_medium": ("21-inch medium cupola", "vents.cupola", "medium"),
    "cupola_large": ("25-inch large cupola", "vents.cupola", "large"),
    "cupola_copper": ("Copper cupola roof", "vents.copper", True),
    "siding_batten": ("Board and batten siding", "siding", "batten"),
    "siding_lap": ("Vinyl lap siding", "siding", "lap"),
    "siding_lp_lap": ("LP lap siding", "siding", "lap"),
    "metal_roof_barn": ("Metal roof (barns)", "roof", "metal"),
    "metal_roof_other": ("Metal roof (other styles)", "roof", "metal"),
    "garage_homestead": (
        "Garage door, Homestead style",
        "garageDoor.style",
        "homestead",
    ),
    "garage_long_panel": ("Garage door, long panels", "garageDoor.panel", "lp"),
    **{
        f"garage_window_{value}": (
            f"Garage door, {value.title()} windows",
            "garageDoor.windows",
            value,
        )
        for value in (
            "plain",
            "cascade",
            "colonial",
            "sunburst",
            "waterton",
            "wyndbridge",
            "somerton",
            "stockton",
            "stockbridge",
            "cathedral",
            "sherwood",
        )
    },
    **{
        f"garage_color_{value}": (
            f"Garage door, {label} color",
            "garageDoor.color",
            value,
        )
        for value, label in (
            ("almond", "Almond"),
            ("brown", "Brown"),
            ("sandstone", "Sandstone"),
            ("barnred", "Barn Red"),
            ("black", "Black"),
            ("darkgray", "Dark Gray"),
            ("lightgray", "Light Gray"),
            ("green", "Green"),
        )
    },
    **{
        f"wall_raise_{inches}": (f"{inches}-inch raised walls", "wallRaise", inches)
        for inches in (6, 12, 18, 24)
    },
}

# Verified against the live catalog screenshots (2026-12-19) and
# inventory/buildsheet_tool.py. In particular, the generic
# SORW/SOERW products are model-dependent, NOT fixed-inch wall raises.
CODE_ALIASES = {
    "SOTD": "dormer_transom",
    "SOCD": "dormer_country",
    "SOCDD": "dormer_country_doors",
    "SOD": "dormer_reverse_gable",
    "SOFD": "dormer_frontier",
    "SOW1836": "win18x36",
    "SOW1827": "win18x27",
    "SOW2436": "win24x36",
    "SOW3036": "win30x36",
    "SOW2447": "win24x47",
    "SPOD3": "single",
    "SPODD5": "double5",
    "SPODD6": "double6",
    "SPOD8": "double8",
    "SPODD8": "double8",  # the same door, written like the 5 ft and 6 ft codes
    "SOD36X76": "single.fiberglass.standard.ph76",
    "SOD5": "double5.fiberglass.standard.ph76",
    "SOD6": "double6.fiberglass.standard.ph80",
    "SONED3": "ned.single",
    "SODDD5": "ned.double5",
    "SONEDDD6": "ned.double6",
    "SORV": "ridge_vent",
    "SOTF": "treated_floor",
    "SOL4": "loft_4",
    "SOR4S": "loft_4_2x6",
    "SOL6": "loft_6",
    "SOL6-2X4": "loft_6_2x4",
    "SOWB2": "workbench",
    "SPOWT": "window_trim",
    "SONEDWT": "ned_window_trim",
    "SOVS": "shutters",
    "SPOBB": "siding_batten",
    "SVOLS": "siding_lap",
    "SVOLP": "siding_lp_lap",
    "SOMR-B": "metal_roof_barn",
    "SOMR-A": "metal_roof_other",
    "SORW6": "wall_raise_6",
    "SORW12": "wall_raise_12",
    "SORW18": "wall_raise_18",
    "SORW24": "wall_raise_24",
    "SVOGV": "gable_vinyl",
    "SPOGV": "gable_painted",
    "SODGV": "gable_deluxe",
    "SOGV": "gable_garden",
    "SOC21": "cupola_medium",
    "SOC25": "cupola_large",
    "SOBOS": "build_on_site",
}


def normalized_name(name):
    """Normalize typographic/spacing differences, not product descriptions."""
    name = (
        str(name or "")
        .lower()
        .translate(
            str.maketrans(
                {"×": "x", "’": "'", "‘": "'", "′": "'", "“": '"', "”": '"', "″": '"'}
            )
        )
    )
    name = re.sub(r'(?<=\d)\s*"\s*(?=x|$|\s)', "", name)
    name = re.sub(r"(?<=\d)\s*[x]\s*(?=\d)", "x", name)
    name = re.sub(r"\s*:\s*", ": ", name)
    name = re.sub(r"(?<=\d)\s*(?:'|feet|foot|ft\.?)\s*", "ft ", name)
    name = re.sub(r"(?<=\d)\s*inch(?:es)?\b", "", name)
    name = re.sub(r'(?<=\d)"', "", name)
    return " ".join(name.split())


_NAME_ALIASES = {
    "18x36 window": "win18x36",
    "window: 18x36": "win18x36",
    "transom dormer": "dormer_transom",
    "country dormer": "dormer_country",
    "frontier dormer": "dormer_frontier",
    "country dormer with doors": "dormer_country_doors",
    "country dormer with door": "dormer_country_doors",
    "reverse gable dormer": "dormer_reverse_gable",
    "18x27 window": "win18x27",
    "24x36 window": "win24x36",
    "30x36 window": "win30x36",
    "24x47 window": "win24x47",
    "24x47 window with transom": "win24x47",
    "24x47 window (with transom)": "win24x47",
    "24x47 window w/ transom": "win24x47",
    "window: 18x27": "win18x27",
    "window: 24x36": "win24x36",
    "window: 30x36": "win30x36",
    "window: 24x47 w/ transom": "win24x47",
    "3ft door": "single",
    "3ft single door": "single",
    "3ft standard door": "single",
    "3ft standard painted door": "single",
    "3ft painted door": "single",
    "5ft painted door": "double5",
    "6ft painted door": "double6",
    "8ft painted door": "double8",
    "5ft double door": "double5",
    "5ft standard double door": "double5",
    "5ft painted double door": "double5",
    "6ft double door": "double6",
    "6ft standard double door": "double6",
    "6ft painted double door": "double6",
    "8ft double door": "double8",
    "8ft standard double door": "double8",
    "8ft painted double door": "double8",
    "3ft deluxe door": "ned.single",
    "5ft deluxe double door": "ned.double5",
    "6ft deluxe double door": "ned.double6",
    "8ft deluxe double door": "ned.double8",
    "9x7 garage door": "garage",
    "9x7 overhead door": "garage",
    "ridge vent": "ridge_vent",
    "treated floor": "treated_floor",
    "pressure treated floor": "treated_floor",
    "pressure-treated floor": "treated_floor",
    "storage loft": "loft",
    "built-in loft": "loft",
    "workbench": "workbench",
    "work bench": "workbench",
    "built-in work bench": "workbench",
    "shutters": "shutters",
    "window trim": "window_trim",
    "miratec window trim": "window_trim",
    "new england window trim - per window": "ned_window_trim",
    "vinyl shutters (pair)": "shutters",
    "board and batten siding": "siding_batten",
    "workbench - 24": "workbench",
    "loft - 4ft wide": "loft_4",
    "4ft loft - 2x6 joists": "loft_4_2x6",
    "6ft wide loft": "loft_6",
    "6ft wide loft, 2x4 joists": "loft_6_2x4",
    "gable vent for vinyl shed": "gable_vinyl",
    "9ft x 7ft garage door": "garage",
    "front porch": "porch",
    "build on site": "build_on_site",
    "build-on-site": "build_on_site",
    "deluxe garden gable vent": "gable_garden",
    "garden gable vent": "gable_garden",
    "deluxe gable vent - half moon": "gable_deluxe",
    "medium cupola": "cupola_medium",
    "large cupola": "cupola_large",
}
# Catalogs often use plural names for an individual product.
for _name, _key in list(_NAME_ALIASES.items()):
    if _name.endswith(("door", "window")):
        _NAME_ALIASES[_name + "s"] = _key

NAME_ALIASES = {normalized_name(name): key for name, key in _NAME_ALIASES.items()}


def designer_mapping_choices():
    return [
        ("", "Automatic (EBMS code or legacy uncoded name)"),
        ("unmapped", "Not a Designer feature"),
        *((key, value[0]) for key, value in OPENINGS.items()),
        *((key, value[0]) for key, value in SETTINGS.items()),
    ]


def option_mapping(option):
    """Return (feature key, precedence) for both import and export."""
    code = str(getattr(option, "code", None) or "").strip().upper()
    # SOPT is intentionally not the selected treated-floor product (SOTF).
    # SOR6 is the six-foot ramp, never a loft. Other catalog-only products
    # have no corresponding Designer geometry or setting.
    if code in {"SOPT", "SOR5", "SOR6", "SOWB"}:
        return None, 2
    key = CODE_ALIASES.get(code)
    if key:
        return key, 2
    configured = getattr(option, "designer_mapping", "")
    if configured:
        return (
            (configured, 1)
            if configured in OPENINGS or configured in SETTINGS
            else (None, 1)
        )
    # Never infer an unknown coded product from its changing display name.
    if code:
        return None, 0
    return NAME_ALIASES.get(normalized_name(option.name)), 0


def feature_label(key):
    record = OPENINGS.get(key) or SETTINGS.get(key)
    return record[0] if record else key


class OptionCatalog:
    """Resolve a feature to an existing product; duplicates are never guessed."""

    def __init__(self, options):
        self.options = defaultdict(list)
        for option in options:
            key, priority = option_mapping(option)
            if key:
                self.options[key].append((priority, option))

    def matches(self, key):
        candidates = self.options.get(key, ())
        if not candidates:
            return []
        highest = max(priority for priority, _ in candidates)
        return [option for priority, option in candidates if priority == highest]

    def resolve(self, *keys):
        for key in keys:
            matches = self.matches(key)
            if len(matches) > 1:
                names = ", ".join(option.name for option in matches)
                raise ValueError(
                    f"Multiple inventory options match {feature_label(key)} ({names}). "
                    "Correct the duplicate product codes or mappings in the Shed Options catalog."
                )
            if matches:
                return matches[0]
        raise ValueError(
            f"No inventory option matches {feature_label(keys[0])}. "
            "Review the Designer mapping in the Shed Options catalog."
        )


def designer_offers(options):
    """Expose only public product choices, never option records or internal notes."""
    catalog = OptionCatalog(options)
    return {
        "requireDeluxe": DORMERS_REQUIRE_DELUXE,
        "dormers": [
            {"id": key, "name": label, "styles": styles}
            for key, (label, styles) in DORMERS.items()
            if len(catalog.matches(f"dormer_{key}")) == 1
        ],
        "win18x36": len(catalog.matches("win18x36")) == 1,
    }


def opening_keys(opening, trim_level):
    kind = opening["type"]
    if kind not in (
        "win18x27",
        "win18x36",
        "win24x36",
        "win30x36",
        "win24x47",
        *DOOR_KINDS,
        "garage",
    ):
        raise ValueError("Choose a recognized door or window.")
    if kind in DOOR_KINDS:
        finish = opening.get("finish", "wood")
        lite = opening.get("lite", "standard")
        hung = opening.get("hung", "slab")
        if finish == "fiberglass":
            key = f"{kind}.fiberglass.{lite}.{hung}"
            if key not in OPENINGS:
                raise ValueError("Choose a supported fiberglass door configuration.")
            return (key,)
        if (finish, lite, hung) != ("wood", "standard", "slab"):
            raise ValueError("Choose a supported wood door configuration.")
        if trim_level == "newengland":
            return f"ned.{kind}", kind
    return (kind,)


# Styles whose windows have no trim unless it is added. Keep in step with
# windowTrimDefault in static/shed_designer/data.js.
STYLES_WITHOUT_WINDOW_TRIM = frozenset({"mini-barn"})


def window_trim_included(style, trim_level):
    """Whether the shed's windows come with trim, so it is not a paid option."""
    return trim_level == "newengland" or style not in STYLES_WITHOUT_WINDOW_TRIM


def setting_selections(config, openings):
    """Yield (field, value, quantity) for selected non-opening features."""
    dormer = config.get("dormer", "none")
    if dormer != "none":
        if not isinstance(dormer, str) or dormer not in DORMERS:
            raise ValueError("Choose a recognized dormer.")
        if config.get("style") not in DORMERS[dormer][1]:
            raise ValueError("Choose a dormer available for this style.")
        if DORMERS_REQUIRE_DELUXE and config.get("trimLevel") != "newengland":
            raise ValueError("Dormers require New England Deluxe trim.")
        yield "dormer", dormer, 1
    garage_count = sum(o["type"] == "garage" for o in openings)
    # Trim is an option only where windows have none by default.
    flags = (
        ("shutters",)
        if window_trim_included(config.get("style"), config.get("trimLevel"))
        else ("shutters", "windowTrim")
    )
    for opening in openings:
        if opening["type"].startswith("win"):
            for flag in flags:
                if opening.get(flag):
                    yield flag, True, 1
    if garage_count:
        garage = config.get("garageDoor", {})
        if not isinstance(garage, dict):
            raise ValueError("Review garage door options.")
        for field, default in (
            ("style", "standard"),
            ("panel", "sp"),
            ("windows", "none"),
            ("color", "white"),
        ):
            value = garage.get(field, default)
            if field == "windows" and garage.get("style", "standard") == "standard":
                continue
            if value != default:
                yield f"garageDoor.{field}", value, garage_count

    for field, default in (
        ("wallRaise", 0),
        ("siding", "panel"),
        ("roof", "shingles"),
        ("vents.gable", "none"),
        ("vents.cupola", "none"),
        ("vents.copper", False),
        ("vents.ridge", False),
        ("flooring", "standard"),
        ("porch", False),
        ("buildOnSite", False),
    ):
        if field.startswith("vents."):
            value = config.get("vents", {}).get(field.split(".")[1], default)
        else:
            value = config.get(field, default)
        if type(value) is not type(default):
            raise ValueError(f"Review {field}.")
        if value != default:
            if field == "vents.gable" and config.get("style") == "hip":
                raise ValueError("Hip roofs do not have gable vents.")
            # The Designer renders one vent on each gable; each is priced individually.
            yield field, value, 2 if field == "vents.gable" else 1

    for value in dict.fromkeys(config.get("interior", [])):
        yield "interior", value, 1
