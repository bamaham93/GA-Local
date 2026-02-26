from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


User = get_user_model()


class NavbarWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="navuser", password="pw")
        self.client.force_login(self.user)

    def test_workflow_dropdown_shows_expected_order(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)

        content = response.content.decode()

        expected_items = [
            "Workflow",
            "1. Shed Creation",
            "2. Transportation &amp; Receiving",
            "3. Inventory",
        ]

        for item in expected_items:
            self.assertIn(item, content)

        positions = [content.index(item) for item in expected_items[1:]]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("4. Sold Sheds", content)

    def test_default_keeps_existing_menus_with_guided_toggle_available(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn("Loads", content)
        self.assertIn("Checklist", content)
        self.assertIn("Inventory", content)
        self.assertIn("Web Tools", content)
        self.assertIn("Use Guided Menu", content)
        self.assertNotIn("Use Full Menu", content)

    def test_checklist_menu_links_to_checklists_page(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('>Checklist<', content)
        self.assertIn('href="/inventory/checklists"', content)

    def test_guided_mode_replaces_legacy_menus_with_escape_hatch(self):
        response = self.client.get(reverse("home"), {"nav": "guided"})
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn("Workflow", content)
        self.assertIn("Use Full Menu", content)

        self.assertNotIn("Load Planning Tool", content)
        self.assertNotIn("Shed List Tool", content)
        self.assertNotIn("Leadtime", content)

    def test_loads_menu_uses_single_link_without_all_truck_loads_entry(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()

        self.assertIn('href="/loads/"', content)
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
