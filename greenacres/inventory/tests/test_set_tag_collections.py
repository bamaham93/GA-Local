import uuid
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission, User
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inventory.set_tag_forms import SetTagItemForm
from inventory.set_tag_models import SetTagCollection, SetTagItem, SetTagSale

pytestmark = pytest.mark.fast


class SaleCollectionsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("collection-staff", is_staff=True)
        self.client.force_login(self.user)
        self.primary = SetTagCollection.objects.create(
            name="Winter", highlight_color="#112233"
        )
        self.extra = SetTagCollection.objects.create(
            name="Autumn", highlight_color="#abcdef"
        )
        self.item = SetTagItem.objects.create(
            collection=self.primary,
            description="Shared chair",
            quantity_available=7,
            color="Oak",
            source_row=4,
        )

    def data(self, **changes):
        self.item.refresh_from_db()
        return dict(
            dict(
                collection=self.primary.pk,
                additional_collections=[self.extra.pk, self.primary.pk],
                description=self.item.description,
                quantity_available=self.item.quantity_available,
                quantity_confirmed="on",
                color="Oak",
                notification_mode="every_sale",
                edit_version=self.item.updated_at.isoformat(),
            ),
            **changes,
        )

    def page(self, **params):
        return self.client.get(reverse("set_tag_list"), params)

    def test_edit_add_reopen_remove_preserves_stock_identity_and_notifications(self):
        url = reverse("set_tag_edit", args=[self.item.pk])
        with patch("inventory.services.set_tags.deliver_sale_safely") as send:
            self.assertEqual(self.client.post(url, self.data()).status_code, 302)
            self.item.refresh_from_db()
            self.assertEqual(list(self.item.additional_collections.all()), [self.extra])
            self.assertEqual(
                (
                    self.item.collection_id,
                    self.item.quantity_available,
                    self.item.source_row,
                    self.item.color,
                ),
                (self.primary.pk, 7, 4, "Oak"),
            )
            self.assertEqual(
                list(
                    self.client.get(url)
                    .context["form"]
                    .initial["additional_collections"]
                ),
                [self.extra],
            )
            self.assertEqual(
                self.client.post(url, self.data(additional_collections=[])).status_code,
                302,
            )
            self.assertFalse(self.item.additional_collections.exists())
            self.assertFalse(SetTagSale.objects.exists())
            send.assert_not_called()

    def test_stale_unauthorized_and_post_validation_race_leave_memberships_unchanged(
        self,
    ):
        self.item.additional_collections.add(self.extra)
        url = reverse("set_tag_edit", args=[self.item.pk])
        stale = self.data(additional_collections=[])
        self.item.quantity_available = 3
        self.item.save()
        self.assertContains(
            self.client.post(url, stale), "This item changed while you were editing"
        )
        self.assertTrue(
            self.item.additional_collections.filter(pk=self.extra.pk).exists()
        )
        form = SetTagItemForm(self.data(additional_collections=[]), instance=self.item)
        self.assertTrue(form.is_valid(), form.errors)
        self.item.save()
        with self.assertRaises(ValidationError):
            form.save()
        self.user.is_staff = False
        self.user.save()
        self.assertEqual(
            self.client.post(url, self.data(additional_collections=[])).status_code, 403
        )
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 3)
        self.assertEqual(list(self.item.additional_collections.all()), [self.extra])

    def test_admin_membership_save_and_stale_flow(self):
        self.user.is_superuser = True
        self.user.save()
        url = reverse("admin:inventory_settagitem_change", args=[self.item.pk])
        self.assertEqual(self.client.post(url, self.data()).status_code, 302)
        self.assertEqual(list(self.item.additional_collections.all()), [self.extra])
        stale = self.data(additional_collections=[])
        self.item.save()
        self.assertContains(
            self.client.post(url, stale), "This item changed while you were editing"
        )
        self.assertEqual(list(self.item.additional_collections.all()), [self.extra])
        self.assertEqual(
            self.client.post(url, self.data(additional_collections=[])).status_code, 302
        )
        self.assertFalse(self.item.additional_collections.exists())

    def test_collection_color_save_change_clear_invalid_and_permissions(self):
        url = reverse("admin:inventory_settagcollection_change", args=[self.primary.pk])
        self.assertNotContains(self.page(), "Set Tag Collections</a>")
        self.assertEqual(
            self.client.post(
                url, {"name": "Winter", "active": "on", "highlight_color": "#999999"}
            ).status_code,
            403,
        )
        self.user.user_permissions.add(
            Permission.objects.get(codename="change_settagcollection")
        )
        self.assertContains(self.page(), "Set Tag Collections</a>")
        for value in ("#A1b2C3", "#ffffff", ""):
            self.assertEqual(
                self.client.post(
                    url, {"name": "Winter", "active": "on", "highlight_color": value}
                ).status_code,
                302,
            )
            self.primary.refresh_from_db()
            self.assertEqual(self.primary.highlight_color, value)
        for value in ("red", "#fff", "#1234567", "#12345g", "#123456; color:red"):
            self.assertContains(
                self.client.post(
                    url, {"name": "Winter", "active": "on", "highlight_color": value}
                ),
                "errorlist",
            )
            self.primary.refresh_from_db()
            self.assertEqual(self.primary.highlight_color, "")
        self.assertEqual(
            SetTagCollection.objects.create(name="No color").highlight_color, ""
        )

    def test_filtered_and_all_rows_tint_and_chips_are_deduplicated(self):
        self.item.additional_collections.add(self.extra, self.primary)
        for sale in (self.primary, self.extra):
            response = self.page(collection=sale.pk)
            self.assertEqual(response.context["page_obj"].paginator.count, 1)
            row = list(response.context["page_obj"])[0]
            self.assertEqual(row.sale_tint, sale.highlight_color)
            self.assertEqual(len(row.sale_collections), 2)
            self.assertContains(response, f'data-item-id="{self.item.pk}"', count=1)
        self.assertEqual(
            list(self.page().context["page_obj"])[0].sale_tint,
            self.primary.highlight_color,
        )
        self.primary.active = False
        self.primary.save()
        response = self.page()
        self.assertEqual(
            list(response.context["page_obj"])[0].sale_tint, self.extra.highlight_color
        )
        self.assertContains(response, "Winter (inactive)")
        self.extra.highlight_color = ""
        self.extra.save()
        self.assertEqual(list(self.page().context["page_obj"])[0].sale_tint, "")
        self.extra.active = False
        self.extra.save()
        self.assertEqual(self.page().context["page_obj"].paginator.count, 0)
        self.assertEqual(
            self.page(collection=self.primary.pk).context["page_obj"].paginator.count, 1
        )
        self.assertEqual(self.page(state="all").context["page_obj"].paginator.count, 1)
        self.item.collection = None
        self.item.save()
        self.assertEqual(self.page().context["page_obj"].paginator.count, 0)
        self.item.additional_collections.clear()
        self.assertEqual(self.page().context["page_obj"].paginator.count, 1)
        self.assertEqual(list(self.page().context["page_obj"])[0].sale_tint, "")

    def test_fallback_name_order_and_no_inactive_tint(self):
        self.primary.highlight_color = ""
        self.primary.save()
        first = SetTagCollection.objects.create(
            name="A sale", highlight_color="#111111"
        )
        inactive = SetTagCollection.objects.create(
            name="0 inactive", active=False, highlight_color="#000000"
        )
        self.item.additional_collections.add(self.extra, first, inactive)
        self.assertEqual(
            list(self.page().context["page_obj"])[0].sale_tint, first.highlight_color
        )

    def test_paginated_counts_search_stock_and_constant_membership_queries(self):
        self.item.additional_collections.add(self.extra)
        for i in range(54):
            item = SetTagItem.objects.create(
                collection=self.primary, description=f"Chair {i:02d}"
            )
            item.additional_collections.add(self.extra, self.primary)
        with CaptureQueriesContext(connection) as queries:
            response = self.page(collection=self.extra.pk)
        self.assertEqual(response.context["page_obj"].paginator.count, 55)
        self.assertEqual(len(response.context["page_obj"]), 50)
        membership_reads = [
            q
            for q in queries
            if "inventory_settagitem_additional_collections" in q["sql"]
            and "SELECT" in q["sql"]
        ]
        self.assertEqual(len(membership_reads), 3)
        second = self.page(collection=self.extra.pk, page=2)
        ids = [i.pk for i in response.context["page_obj"]] + [
            i.pk for i in second.context["page_obj"]
        ]
        self.assertEqual(len(set(ids)), 55)
        self.assertEqual(
            self.page(collection=self.extra.pk, q="Shared")
            .context["page_obj"]
            .paginator.count,
            1,
        )
        SetTagItem.objects.filter(pk=self.item.pk).update(quantity_available=0)
        self.assertEqual(
            self.page(collection=self.extra.pk, state="sold")
            .context["page_obj"]
            .paginator.count,
            1,
        )
        SetTagItem.objects.filter(pk=self.item.pk).update(quantity_confirmed=False)
        self.assertEqual(
            self.page(collection=self.extra.pk, state="unknown")
            .context["page_obj"]
            .paginator.count,
            1,
        )

    def test_selling_shared_item_uses_one_stock_balance_and_primary_snapshot(self):
        self.item.additional_collections.add(self.extra)
        with self.captureOnCommitCallbacks(execute=True), patch(
            "inventory.services.set_tags.deliver_sale_safely"
        ) as deliver:
            response = self.client.post(
                reverse("set_tag_detail", args=[self.item.pk]),
                {"quantity": 2, "submission_key": uuid.uuid4()},
            )
        self.assertEqual(response.status_code, 302)
        sale = SetTagSale.objects.get(item=self.item)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 5)
        self.assertEqual(self.item.collection_id, self.primary.pk)
        self.assertEqual(list(self.item.additional_collections.all()), [self.extra])
        self.assertEqual(sale.remaining_quantity, 5)
        deliver.assert_called_once_with(sale.pk)
        for group in (self.primary, self.extra):
            row = list(self.page(collection=group.pk).context["page_obj"])[0]
            self.assertEqual(row.quantity_available, 5)
