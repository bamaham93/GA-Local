from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


User = get_user_model()


class NavbarWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="navuser", password="pw")
        self.client.force_login(self.user)

    def test_primary_nav_shows_expected_top_level_items(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)

        content = response.content.decode()

        expected_items = [
            "Wishlist",
            "Loads",
            "Wiki",
            "Inventory",
            "Sold Sheds",
            "Reporting",
            "Web Tools",
        ]
        for item in expected_items:
            self.assertIn(item, content)

        self.assertNotIn("Workflow", content)
        self.assertNotIn("Use Guided Menu", content)
        self.assertNotIn("Use Full Menu", content)

    def test_primary_nav_order(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        ordered_items = ["Wishlist", "Loads", "Reporting", "Sold Sheds"]
        positions = [content.index(item) for item in ordered_items]
        self.assertEqual(positions, sorted(positions))

    def test_web_tools_contains_wiki_links_without_legacy_reference(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn("Conditions", content)
        self.assertIn("Lead Time", content)
        self.assertIn("Checklist", content)
        self.assertIn("ToDos", content)
        self.assertNotIn("Reference", content)
        self.assertIn("Wiki", content)
        self.assertIn("Vendor Links", content)
        self.assertIn('href="/wiki/"', content)
        self.assertIn('href="/reference/vendor-links/"', content)

    def test_staff_web_tools_contains_wiki_links(self):
        staff_user = User.objects.create_user(
            username="staffnav", password="pw", is_staff=True
        )
        self.client.force_login(staff_user)

        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn("Wiki", content)
        self.assertIn("Vendor Links", content)
        self.assertIn('href="/wiki/"', content)
        self.assertIn('href="/reference/vendor-links/"', content)
        self.assertNotIn("Reference", content)

    def test_checklist_menu_links_to_checklists_page(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('>Checklist<', content)
        self.assertIn('href="/inventory/checklists"', content)

    def test_loads_menu_uses_single_link_without_all_truck_loads_entry(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('href="/inventory/loads"', content)
        self.assertIn('href="/delivery/extra-load-items/"', content)
        self.assertNotIn("All Truck Loads", content)
        self.assertNotIn("Load Planning Tool", content)


    def test_inventory_menu_has_single_sold_entry_linked_to_explorer(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('href="/reports/explorer/?scope=sold"', content)
        self.assertEqual(content.count('href="/reports/explorer/?scope=sold"'), 1)
        self.assertIn('>Sold Sheds<', content)
        self.assertNotIn('Sold Sheds List', content)
        self.assertNotIn('Sold Sheds Explorer', content)

    def test_logistics_graph_is_under_reporting_menu(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        logistics_link = 'href="/delivery/logistics-graph/"'
        self.assertIn(logistics_link, content)
        self.assertEqual(content.count(logistics_link), 1)
        self.assertLess(content.index("Reporting"), content.index(logistics_link))

    def test_shed_signs_pdf_is_under_reporting_menu(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        shed_signs_link = 'href="/reports/shed-signs/pdf/"'
        self.assertIn(shed_signs_link, content)
        self.assertEqual(content.count(shed_signs_link), 1)
        self.assertIn(">Shed Signs PDF<", content)
        self.assertLess(content.index("Reporting"), content.index(shed_signs_link))

    def test_po_shipping_import_is_under_web_tools_menu(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        po_import_link = 'href="/inventory/po_shipping_pdf_import/"'
        self.assertIn(po_import_link, content)
        self.assertEqual(content.count(po_import_link), 1)
        self.assertLess(content.index("Web Tools"), content.index(po_import_link))
        self.assertIn(">PO Shipping PDF Import<", content)

    def test_management_tab_is_not_rendered(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)

        content = response.content.decode()
        self.assertNotIn(">Management<", content)
