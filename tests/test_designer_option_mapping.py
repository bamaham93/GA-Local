"""Designer mapping regression tests independent of the database."""

from types import SimpleNamespace

import pytest
from inventory.designer_option_mapping import (
    OPENINGS,
    OptionCatalog,
    opening_keys,
    option_mapping,
)

pytestmark = pytest.mark.ultra_fast


def option(name, code=None, designer_mapping=""):
    return SimpleNamespace(name=name, code=code, designer_mapping=designer_mapping)


@pytest.mark.parametrize(
    "name,code,key",
    [
        ("3' Painted Door", "SPOD3", "single"),
        ("5' Painted Door", "SPODD5", "double5"),
        ("6' Painted Door", "SPODD6", "double6"),
        ("8' Double Door", "SPOD8", "double8"),
        ("8' Double Door", "SPODD8", "double8"),
        ("8' Double Door", None, "double8"),
        ("8' Deluxe Double Door", None, "ned.double8"),
        ("5' Deluxe Double Door", "SODDD5", "ned.double5"),
        ("Window: 24x26", "SOW2436", "win24x36"),
        ("Renamed window product", "SOW2436", "win24x36"),
        ("24x36 Window", "UNKNOWN", None),
        ("Renamed vent", "SPOGV", "gable_painted"),
        ("Renamed vent", "SVOGV", "gable_vinyl"),
        ("Renamed vent", "SODGV", "gable_deluxe"),
        ("Renamed vent", "SOGV", "gable_garden"),
        ("Window: 24x36", "SOW2436", "win24x36"),
        ("Window: 18x27", "SOW1827", "win18x27"),
        ("Window: 24x47 W/ Transom", "SOW2447", "win24x47"),
        ("Pressure Treated Floor", "SOPT", None),
        ("Treated Floor", "SOTF", "treated_floor"),
        ("Miratec Window Trim", "SPOWT", "window_trim"),
        ("New England Window Trim - Per Window", "SONEDWT", "ned_window_trim"),
        ("Vinyl Shutters (pair)", "SOVS", "shutters"),
        ("Raised Wall - 12", "SORW12", "wall_raise_12"),
        ("4' Loft - 2x6 Joists", "SOR4S", "loft_4_2x6"),
        ("6' Wide Loft", "SOL6", "loft_6"),
        ("6' Wide Loft, 2x4 Joists", "SOL6-2X4", "loft_6_2x4"),
        ("Ramp For 6' Door", "SOR6", None),
        ("Renamed ramp", "SOR6", None),
        ("56-inch Painted Double Door", "SPODD54", None),
        ("3' Dutch Door", "SODD3", None),
        (
            "5' Prehung Door W/o Window",
            "SOD5",
            "double5.fiberglass.standard.ph76",
        ),
        ("24″ × 36″ Window", None, "win24x36"),
        ("5′ Double Doors", None, "double5"),
    ],
)
def test_catalog_identity(name, code, key):
    assert option_mapping(option(name, code))[0] == key


def test_duplicate_code_requires_catalog_cleanup():
    wrong = option("Window: 24x26", "SOW2436")
    right = option("Window: 24x36", "SOW2436")
    with pytest.raises(ValueError, match="Multiple inventory options"):
        OptionCatalog([wrong, right]).resolve("win24x36")


def test_verified_code_wins_and_manual_mapping_handles_uncoded_products():
    original = option("5' Painted Door", "SPODD5")
    replacement = option("Custom product name", designer_mapping="double5")
    assert OptionCatalog([original, replacement]).resolve("double5") is original
    assert OptionCatalog([replacement]).resolve("double5") is replacement
    assert (
        option_mapping(option("5' Painted Door", "SPODD5", "unmapped"))[0] == "double5"
    )
    assert option_mapping(option("5' Painted Door", None, "unmapped"))[0] is None


def test_duplicate_manual_mappings_fail_not_guess():
    catalog = OptionCatalog(
        [
            option("Door A", designer_mapping="double5"),
            option("Door B", designer_mapping="double5"),
        ]
    )
    with pytest.raises(ValueError, match="Multiple inventory options"):
        catalog.resolve("double5")


def test_fiberglass_variants_are_not_substituted_with_wood():
    opening = {
        "type": "single",
        "finish": "fiberglass",
        "lite": "15lite",
        "hung": "ph80",
    }
    keys = opening_keys(opening, "signature")
    assert OPENINGS[keys[0]][1] == opening
    with pytest.raises(ValueError, match="No inventory option"):
        OptionCatalog([option("3' Painted Door", "SPOD3")]).resolve(*keys)


def test_public_options_require_one_real_product_with_verified_identity():
    from inventory.designer_option_mapping import designer_offers

    products = [
        option("Transom", "SOTD"),
        option("Country", "SOCD"),
        option("Other", "SOCD"),
        option("Frontier Dormer", "UNKNOWN"),
        option("Frontier", designer_mapping="dormer_frontier"),
        option("Narrow window", "SOW1836"),
    ]
    offered = designer_offers(products)
    assert [item["id"] for item in offered["dormers"]] == ["transom", "frontier"]
    assert offered["win18x36"]
    assert designer_offers([])["dormers"] == []


def test_dormer_eligibility_applies_to_server_saves():
    from inventory.designer_option_mapping import setting_selections

    config = {"style": "dutch-barn", "dormer": "transom", "trimLevel": "newengland"}
    assert list(setting_selections(config, [])) == [("dormer", "transom", 1)]
    for invalid in ["country", "urban", "frontier", ["transom"]]:
        with pytest.raises(ValueError, match="dormer"):
            list(setting_selections({**config, "dormer": invalid}, []))


def test_dormer_trim_rule_is_shared_and_can_be_relaxed(monkeypatch):
    from inventory import designer_option_mapping as mapping

    design = {"style": "classic", "dormer": "country", "trimLevel": "signature"}
    with pytest.raises(ValueError, match="Deluxe"):
        list(mapping.setting_selections(design, []))
    monkeypatch.setattr(mapping, "DORMERS_REQUIRE_DELUXE", False)
    assert not mapping.designer_offers([])["requireDeluxe"]
    assert list(mapping.setting_selections(design, [])) == [("dormer", "country", 1)]


def test_eight_foot_double_door_is_wood_only():
    door = {"type": "double8"}
    assert opening_keys(door, "signature") == ("double8",)
    assert opening_keys(door, "newengland") == ("ned.double8", "double8")
    with pytest.raises(ValueError, match="fiberglass"):
        opening_keys({**door, "finish": "fiberglass"}, "signature")

    # A Deluxe shed falls back to the standard option until a Deluxe one exists.
    standard = option("8' Double Door", "SPOD8")
    catalog = OptionCatalog([standard])
    assert catalog.resolve(*opening_keys(door, "newengland")) is standard
