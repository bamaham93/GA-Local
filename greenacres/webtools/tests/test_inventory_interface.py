from types import SimpleNamespace

from webtools.InventoryInterface import compare_shed_lists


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
