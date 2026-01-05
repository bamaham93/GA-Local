# file: webtools/tests/test_inventory_interface_edges.py
from types import SimpleNamespace

from webtools.InventoryInterface import compare_shed_lists


def _inv(s):
    return SimpleNamespace(serial=s)


def test_inactive_alias_no_promotion():
    web = [{"serial": "W123"}]
    inv = [_inv("LS123")]
    # alias_map empty simulates inactive/absent alias
    web_only, inv_only, both = compare_shed_lists(
        web_list=web, inventory_list=inv, alias_map={}
    )
    assert both == []
    assert [w["serial"] for w in web_only] == ["W123"]
    assert [i.serial for i in inv_only] == ["LS123"]
