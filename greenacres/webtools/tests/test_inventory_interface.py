from types import SimpleNamespace

from webtools.InventoryInterface import compare_shed_lists, _parse_size_from_description


def _inv(serial: str):
    return SimpleNamespace(serial=serial)


def test_alias_moves_web_item_into_inventory_and_web():
    web_list = [{"serial": "W123", "img_link": "x", "description": "Test"}]
    inventory_list = [_inv("LS123")]
    alias_map = {"W123": "LS123"}
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map=alias_map
    )
    assert web_only == []
    assert inv_only == []
    assert len(both) == 1
    assert both[0] is web_list[0]


def test_alias_matching_normalizes_case_and_whitespace():
    web_list = [{"serial": " cc-ls254287 ", "img_link": "x", "description": "Test"}]
    inventory_list = [_inv("LS254287")]
    alias_map = {" CC-LS254287 ": " ls254287 "}
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map=alias_map
    )
    assert web_only == []
    assert inv_only == []
    assert len(both) == 1
    assert both[0] is web_list[0]


def test_exact_inventory_serial_takes_precedence_over_alias():
    web_list = [{"serial": "LS254287", "img_link": "x", "description": "Test"}]
    inventory_list = [_inv("LS254287"), _inv("LS254187")]
    alias_map = {"LS254287": "LS254187"}
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map=alias_map
    )
    assert web_only == []
    assert [shed.serial for shed in inv_only] == ["LS254187"]
    assert len(both) == 1
    assert both[0] is web_list[0]


def test_exact_match_normalizes_case_and_whitespace():
    web_list = [{"serial": " ls254287 "}]
    inventory_list = [_inv("LS254287")]
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map=None
    )
    assert web_only == []
    assert inv_only == []
    assert len(both) == 1


def test_exact_match_without_alias():
    web_list = [{"serial": "LS244018"}]
    inventory_list = [_inv("LS244018")]
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map=None
    )
    assert web_only == []
    assert inv_only == []
    assert len(both) == 1
    assert both[0]["serial"] == "LS244018"


def test_no_alias_no_match_stays_separate():
    web_list = [{"serial": "W999"}]
    inventory_list = [_inv("LS123")]
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map={}
    )
    assert len(web_only) == 1 and web_only[0]["serial"] == "W999"
    assert len(inv_only) == 1 and inv_only[0].serial == "LS123"
    assert both == []


def test_duplicate_web_entries_preserved_in_both():
    web_list = [{"serial": "W123"}, {"serial": "W123"}]
    inventory_list = [_inv("LS123")]
    alias_map = {"W123": "LS123"}
    web_only, inv_only, both = compare_shed_lists(
        web_list=web_list, inventory_list=inventory_list, alias_map=alias_map
    )
    assert web_only == []
    assert inv_only == []
    assert len(both) == 2
    assert [w["serial"] for w in both] == ["W123", "W123"]


def test_web_only_sorted_by_size():
    web_list = [
        {"serial": "LS003", "description": "12x20 Apex Shed", "status": "Available"},
        {"serial": "LS001", "description": "8x10 Lean-To Shed", "status": "Available"},
        {"serial": "LS002", "description": "10x16 Gambrel Shed", "status": "Available"},
    ]
    web_only, _, _ = compare_shed_lists(
        web_list=web_list, inventory_list=[], alias_map={}
    )
    descriptions = [w["description"] for w in web_only]
    assert descriptions == [
        "8x10 Lean-To Shed",
        "10x16 Gambrel Shed",
        "12x20 Apex Shed",
    ]


def test_parse_size_from_description():
    assert _parse_size_from_description("12x20 Apex Shed") == (12, 20)
    assert _parse_size_from_description("8x10 Lean-To") == (8, 10)
    assert _parse_size_from_description("No Size Here") == (0, 0)
    assert _parse_size_from_description("") == (0, 0)
