from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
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
            "Shed Orders &amp; Loads",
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

        ordered_items = ["Shed Orders", "Reporting", "Sold Sheds"]
        positions = [content.index(item) for item in ordered_items]
        self.assertEqual(positions, sorted(positions))

    def test_web_tools_contains_wiki_links_without_legacy_reference(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn("Conditions", content)
        self.assertIn("Lead Time", content)
        self.assertIn("Checklist", content)
        self.assertIn("Projects &amp; Tasks", content)
        self.assertIn('href="/todo/"', content)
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

        self.assertIn(">Checklist<", content)
        self.assertIn('href="/inventory/checklists"', content)

    def test_shed_orders_loads_menu_links_to_workspace_entry(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn("Shed Orders &amp; Loads", content)
        self.assertIn(f'href="{reverse("wishlist")}"', content)
        self.assertEqual(content.count(f'href="{reverse("wishlist")}"'), 1)

    def test_shed_orders_loads_tabs_are_shared_with_load_pages(self):
        response = self.client.get(reverse("wishlist"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('aria-label="Shed orders and loads workspace"', content)
        self.assertIn(">Shed Orders</a>", content)
        for route_name in (
            "wishlist",
            "loads",
            "load_planning_dashboard",
            "extra_load_items_dashboard",
        ):
            self.assertIn(f'href="{reverse(route_name)}"', content)
        self.assertIn('aria-current="page"', content)

    def test_inventory_menu_has_single_sold_entry_linked_to_explorer(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('href="/reports/explorer/?scope=sold"', content)
        self.assertEqual(content.count('href="/reports/explorer/?scope=sold"'), 1)
        self.assertIn(">Sold Sheds<", content)
        self.assertNotIn("Sold Sheds List", content)
        self.assertNotIn("Sold Sheds Explorer", content)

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

    def test_shed_list_tool_is_under_reporting_menu(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        shed_list_link = 'href="/webtools/"'
        self.assertIn(shed_list_link, content)
        self.assertEqual(content.count(">Shed List Tool<"), 1)
        self.assertLess(content.index("Reporting"), content.index(">Shed List Tool<"))
        self.assertLess(content.index(">Shed List Tool<"), content.index("Web Tools"))

    def test_pdf_inventory_report_is_under_reporting_menu(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        pdf_report_link = 'href="/reports/inventory/pdf/"'
        self.assertIn(pdf_report_link, content)
        self.assertIn(">PDF Inventory Report<", content)
        self.assertLess(
            content.index("Reporting"), content.index(">PDF Inventory Report<")
        )

    def test_po_shipping_import_is_not_under_web_tools_menu(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        po_import_link = 'href="/inventory/po_shipping_pdf_import/"'
        self.assertNotIn(po_import_link, content)
        self.assertNotIn(">PO Shipping PDF Import<", content)

    def test_po_shipping_import_is_under_management_menu(self):
        management_group, _ = Group.objects.get_or_create(name="Management")
        self.user.groups.add(management_group)

        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        po_import_link = 'href="/inventory/po_shipping_pdf_import/"'
        self.assertIn(po_import_link, content)
        self.assertEqual(content.count(po_import_link), 1)
        self.assertIn(">PO Shipping PDF Import<", content)
        self.assertLess(
            content.index(">Management Dashboard<"), content.index(po_import_link)
        )

    def test_management_tab_is_not_rendered(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)

        content = response.content.decode()
        self.assertNotIn(">Management<", content)
