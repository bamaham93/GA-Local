from types import SimpleNamespace

from django.test import TestCase
from webtools.InventoryInterface import compare_shed_lists


class CompareShedListsTest(TestCase):
    """
    Tests the comparison of the different shed lists, from inventory vs. web, vs. clearance.
    """

    def setUp(self):
        # Inventory = Django objects with __str__ returning serial
        self.inventory = [
            SimpleNamespace(serial="LS123456", __str__=lambda self=self: "LS123456"),
            SimpleNamespace(serial="LS234567", __str__=lambda self=self: "LS234567"),
        ]

        # Web = dicts with 'serial' key
        self.web = [
            {"serial": "LS123456", "title": "8x12 Cape Cod"},
            {"serial": "LS999999", "title": "10x16 Quaker"},
        ]

    def test_compare_sheds(self):
        web_only, inventory_only, both = compare_shed_lists(self.web, self.inventory)

        web_serials = [s["serial"] for s in web_only]
        inventory_serials = [s.serial for s in inventory_only]
        both_serials = [s["serial"] for s in both]

        self.assertEqual(web_serials, ["LS999999"])  # On web only
        self.assertEqual(inventory_serials, ["LS234567"])  # In inventory only
        self.assertEqual(both_serials, ["LS123456"])  # In both


class CompareShedListsEdgeCases(TestCase):
    def test_empty_lists(self):
        web = []
        inventory = []
        w, i, both = compare_shed_lists(web, inventory)
        self.assertEqual(w, [])
        self.assertEqual(i, [])
        self.assertEqual(both, [])

    def test_all_match(self):
        inventory = [
            SimpleNamespace(serial="LS123", __str__=lambda self=self: "LS123"),
            SimpleNamespace(serial="LS456", __str__=lambda self=self: "LS456"),
        ]
        web = [
            {"serial": "LS123"},
            {"serial": "LS456"},
        ]
        w, i, both = compare_shed_lists(web, inventory)
        self.assertEqual(len(both), 2)
        self.assertEqual(w, [])
        self.assertEqual(i, [])

    def test_all_inventory_no_web(self):
        inventory = [
            SimpleNamespace(serial="LS123", __str__=lambda self=self: "LS123"),
            SimpleNamespace(serial="LS456", __str__=lambda self=self: "LS456"),
        ]
        web = []
        w, i, both = compare_shed_lists(web, inventory)
        self.assertEqual(len(i), 2)
        self.assertEqual(w, [])
        self.assertEqual(both, [])

    def test_duplicate_web_serials(self):
        inventory = [
            SimpleNamespace(serial="LS123", __str__=lambda self=self: "LS123"),
        ]
        web = [
            {"serial": "LS123"},
            {"serial": "LS123"},
        ]
        w, i, both = compare_shed_lists(web, inventory)
        self.assertEqual(len(both), 2)  # Both entries matched
        self.assertEqual(w, [])
        self.assertEqual(i, [])


class CompareShedListsTest(TestCase):
    """
    Tests the comparison of the different shed lists, from inventory vs. web.
    """

    def setUp(self):
        # Inventory = objects whose __str__ returns the serial (to mirror your app)
        self.inventory = [
            SimpleNamespace(serial="LS123456", __str__=lambda self=self: "LS123456"),
            SimpleNamespace(serial="LS234567", __str__=lambda self=self: "LS234567"),
        ]

        # Web = dicts with 'serial' key
        self.web = [
            {"serial": "LS123456", "title": "8x12 Cape Cod"},
            {"serial": "LS999999", "title": "10x16 Quaker"},
        ]

    def test_compare_sheds(self):
        web_only, inventory_only, both = compare_shed_lists(self.web, self.inventory)

        web_serials = [s["serial"] for s in web_only]
        inventory_serials = [s.serial for s in inventory_only]
        both_serials = [s["serial"] for s in both]

        self.assertEqual(web_serials, ["LS999999"])  # On web only
        self.assertEqual(inventory_serials, ["LS234567"])  # In inventory only
        self.assertEqual(both_serials, ["LS123456"])  # In both


class CompareShedListsEdgeCases(TestCase):
    def test_empty_lists(self):
        w, i, both = compare_shed_lists([], [])
        self.assertEqual(w, [])
        self.assertEqual(i, [])
        self.assertEqual(both, [])

    def test_all_match(self):
        inventory = [
            SimpleNamespace(serial="LS123", __str__=lambda self=self: "LS123"),
            SimpleNamespace(serial="LS456", __str__=lambda self=self: "LS456"),
        ]
        web = [{"serial": "LS123"}, {"serial": "LS456"}]
        w, i, both = compare_shed_lists(web, inventory)
        self.assertEqual(len(both), 2)
        self.assertEqual(w, [])
        self.assertEqual(i, [])

    def test_all_inventory_no_web(self):
        inventory = [
            SimpleNamespace(serial="LS123", __str__=lambda self=self: "LS123"),
            SimpleNamespace(serial="LS456", __str__=lambda self=self: "LS456"),
        ]
        w, i, both = compare_shed_lists([], inventory)
        self.assertEqual(len(i), 2)
        self.assertEqual(w, [])
        self.assertEqual(both, [])

    def test_duplicate_web_serials(self):
        inventory = [SimpleNamespace(serial="LS123", __str__=lambda self=self: "LS123")]
        web = [{"serial": "LS123"}, {"serial": "LS123"}]
        w, i, both = compare_shed_lists(web, inventory)
        # Current behavior (by design): duplicate web items remain duplicated in 'both'
        self.assertEqual(len(both), 2)
        self.assertEqual(w, [])
        self.assertEqual(i, [])

    def test_mixed_case_web_serials_do_not_match(self):
        """Documents current strict matching (case-sensitive)."""
        inventory = [SimpleNamespace(serial="LSabc", __str__=lambda self=self: "LSabc")]
        web = [{"serial": "LSABC"}]
        w, i, both = compare_shed_lists(web, inventory)
        self.assertEqual([s["serial"] for s in w], ["LSABC"])
        self.assertEqual([s.serial for s in i], ["LSabc"])
        self.assertEqual(both, [])
