from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from inventory.models import ExtraLoadItem, Shed, TruckLoad
from inventory.services.po_shipping_pdf import (
    POShippingLine,
    POShippingRow,
    record_received_po_quantities,
)


class ExtraWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ordinary")
        self.client.force_login(self.user)
        self.load = TruckLoad.objects.create(
            year=2026, load_number=53, pickup_date=date(2026, 1, 1)
        )
        self.next = TruckLoad.objects.create(year=2026, load_number=54)
        self.item = ExtraLoadItem.objects.create(
            name="Dining set", load=self.load, po_number="M12345"
        )

    def action(self, name, *items, **kwargs):
        return self.client.post(
            reverse("extra_item_action"),
            {
                "items": [f"{i.pk}:{i.revision}" for i in items or [self.item]],
                "action": name,
                **kwargs,
            },
        )

    def test_create_edit_and_stale_edit(self):
        data = {"name": "Chairs", "category": "furniture", "customer_code": "smith"}
        response = self.client.post(
            reverse("add_extra_load_item"), data, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        item = ExtraLoadItem.objects.get(name="Chairs")
        self.assertEqual(item.activity.get().actor, self.user)
        url = reverse("edit_extra_load_item", args=[item.pk])
        data.update(name="Four chairs", revision=item.revision, load=self.next.pk)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.post(url, data).status_code, 409)
        self.assertEqual(
            item.activity.first().changes["name"], ["Chairs", "Four chairs"]
        )
        self.assertContains(
            self.client.get(reverse("extra_item_detail", args=[item.pk])), "Four chairs"
        )

    def test_moves_keep_history_on_both_loads_and_clear_placement(self):
        shed = Shed.objects.create(
            serial="SX", load=self.load, width="10", length="12", style="M"
        )
        self.item.contained_in_sheds.add(shed)
        with patch("inventory.pallet_signals.parse_and_estimate_pallets") as estimate:
            self.assertEqual(
                self.action(
                    "move", load_id=self.next.pk, reason="Did not arrive"
                ).status_code,
                200,
            )
            estimate.assert_not_called()
        self.item.refresh_from_db()
        self.assertFalse(self.item.contained_in_sheds.exists())
        event = self.item.activity.get()
        self.assertEqual(
            (event.previous_load, event.new_load, event.actor),
            (self.load, self.next, self.user),
        )
        for load in (self.load, self.next):
            self.assertContains(
                self.client.get(reverse("review_load", args=[load.pk])),
                "Did not arrive",
            )
        self.assertEqual(self.action("unassign").status_code, 200)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.load_id)

    def test_bulk_stale_item_rolls_back_whole_operation(self):
        other = ExtraLoadItem.objects.create(name="Second")
        ExtraLoadItem.objects.filter(pk=other.pk).update(revision=1)
        self.assertEqual(self.action("receive", self.item, other).status_code, 400)
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_received)
        self.assertFalse(self.item.activity.exists())

    def test_anonymous_and_get_cannot_change(self):
        self.assertEqual(self.client.get(reverse("extra_item_action")).status_code, 405)
        self.client.logout()
        self.assertEqual(self.action("cancel").status_code, 302)
        self.assertFalse(self.item.activity.exists())

    def test_receipt_and_reversal_keep_load(self):
        self.assertEqual(self.action("receive").status_code, 200)
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_received)
        self.assertEqual(self.item.received_by, self.user)
        self.assertFalse(self.item.on_deck)
        self.assertEqual(self.action("move", load_id=self.next.pk).status_code, 400)
        response = self.client.get(reverse("extra_load_items_dashboard"))
        self.assertEqual(len(response.context["received_rows"]), 1)
        self.assertEqual(response.context["assigned_count"], 0)
        self.assertEqual(self.action("reopen").status_code, 200)
        self.item.refresh_from_db()
        self.assertTrue(self.item.on_deck)
        self.assertEqual(self.item.load, self.load)

    def test_receive_all_and_stale_list(self):
        url = reverse("receive_load", args=[self.load.pk])
        self.client.post(url, {"extras": "all", "expected_extras": ["93:0"]})
        self.load.refresh_from_db()
        self.assertIsNone(self.load.received_date)
        self.client.post(
            url, {"extras": "all", "expected_extras": [f"{self.item.pk}:0"]}
        )
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_received)
        self.assertEqual(self.item.activity.get().source, "Receive load")

    def test_receive_none_then_move_missing_item(self):
        self.client.post(
            reverse("receive_load", args=[self.load.pk]), {"extras": "none"}
        )
        response = self.client.get(reverse("extra_load_items_dashboard"))
        self.assertEqual(response.context["attention_count"], 1)
        self.assertEqual(self.action("move", load_id=self.next.pk).status_code, 200)

    def test_cancel_restore_and_closed_destinations(self):
        self.assertEqual(self.action("cancel").status_code, 200)
        self.item.refresh_from_db()
        self.assertFalse(ExtraLoadItem.objects.outstanding().exists())
        self.assertIsNone(self.item.load_id)
        self.assertEqual(self.action("restore").status_code, 200)
        self.item.refresh_from_db()
        self.assertTrue(self.item.outstanding)
        self.load.received_date = date(2026, 1, 2)
        self.load.save()
        self.assertEqual(self.action("move", load_id=self.load.pk).status_code, 404)
        response = self.client.post(
            reverse("add_extra_load_item"),
            {"name": "No", "load": self.load.pk, "category": "misc"},
        )
        self.assertIn("load", response.context["form"].errors)

    def test_po_identity_exact_audited_and_idempotent(self):
        other = ExtraLoadItem.objects.create(name="PO M123456")
        row = POShippingRow(
            "M12345", None, "", lines=[POShippingLine(received_quantity=Decimal("2"))]
        )
        self.assertEqual(record_received_po_quantities([row], user=self.user), (1, 0))
        self.assertEqual(record_received_po_quantities([row], user=self.user), (0, 0))
        self.assertEqual(self.item.activity.get().actor, self.user)
        other.refresh_from_db()
        self.assertFalse(other.is_received)

    def test_duplicate_po_is_not_automatically_received(self):
        ExtraLoadItem.objects.create(name="PO M12345")
        row = POShippingRow(
            "M12345", None, "", lines=[POShippingLine(received_quantity=Decimal("2"))]
        )
        self.assertEqual(record_received_po_quantities([row], user=self.user), (0, 0))
        self.assertEqual(ExtraLoadItem.objects.outstanding().count(), 2)

    def test_admin_edits_also_write_activity(self):
        admin = User.objects.create_superuser("admin", password="testing-only")
        self.client.force_login(admin)
        url = reverse("admin:inventory_extraloaditem_change", args=[self.item.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = {
            "name": "Updated",
            "category": "furniture",
            "checklist_type": "ordered_shed",
            "load": self.next.pk,
            "po_number": self.item.po_number,
            "_save": "Save",
        }
        for inline in response.context["inline_admin_formsets"]:
            data.update(
                {
                    f"{inline.formset.prefix}-TOTAL_FORMS": "0",
                    f"{inline.formset.prefix}-INITIAL_FORMS": "0",
                }
            )
        self.assertEqual(self.client.post(url, data).status_code, 302)
        entry = self.item.activity.get()
        self.assertEqual(
            (entry.actor, entry.source, entry.previous_load, entry.new_load),
            (admin, "Admin", self.load, self.next),
        )

    def test_both_receiving_forms_offer_the_same_whole_item_choice(self):
        self.load.pickup_date = date.today()
        self.load.save(update_fields=["pickup_date"])
        for page in ("loads", "load_planning_dashboard"):
            response = self.client.get(reverse(page))
            self.assertContains(response, "Leave all extra items pending")
            self.assertContains(
                response, f'name="expected_extras" value="{self.item.pk}:0"'
            )

    def test_bulk_move_and_receive_an_unassigned_item(self):
        second = ExtraLoadItem.objects.create(name="Second")
        self.assertEqual(
            self.action("move", self.item, second, load_id=self.next.pk).status_code,
            200,
        )
        second.refresh_from_db()
        self.assertEqual(second.load, self.next)
        self.assertEqual(self.action("unassign", second).status_code, 200)
        second.refresh_from_db()
        self.assertEqual(self.action("receive", second).status_code, 200)
        self.assertNotIn(
            second,
            self.client.get(reverse("review_load", args=[self.next.pk])).context[
                "unassigned_extra_items"
            ],
        )
