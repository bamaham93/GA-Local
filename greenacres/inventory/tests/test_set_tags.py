import csv
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, close_old_connections, connection
from django.db.models.query import QuerySet
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from inventory.management.commands.import_set_tags import parse_row
from inventory.models import OperationalEmailAttempt
from inventory.services.set_tags import (
    external_link,
    record_sale,
    send_item_test_email,
    send_sale_notification,
)
from inventory.set_tag_forms import SetTagItemForm
from inventory.set_tag_models import (
    SetTagCollection,
    SetTagEmailRecipient,
    SetTagItem,
    SetTagSale,
)

pytestmark = pytest.mark.fast

SENDER = {
    "configured": True,
    "from_email": "sender@example.com",
    "smtp_username": "sender@example.com",
    "smtp_password": "test-password",
}


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CROSSCUT_DISCOVERY_ENV="production",
)
class SetTagTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sales")
        self.collection = SetTagCollection.objects.create(
            name="Holiday Sale 2026",
            source_link="https://docs.google.com/spreadsheets/d/example/edit",
        )
        self.item = SetTagItem.objects.create(
            collection=self.collection,
            description="Pillow",
            item_number="PILLOW-1",
            quantity_available=5,
            ebms_po_number="PO123",
            ebms_invoice_number="INV456",
            color="Blue",
            discount_percent=25,
        )
        SetTagEmailRecipient.objects.create(email="marketing@example.com")
        self.client.force_login(self.user)

    def sale(self, **kwargs):
        return record_sale(
            item_id=self.item.pk,
            quantity=kwargs.pop("quantity", 1),
            user=self.user,
            submission_key=kwargs.pop("submission_key", uuid.uuid4()),
            **kwargs
        )

    def test_partial_sale_atomic_and_history_snapshot(self):
        with self.captureOnCommitCallbacks(execute=True), patch(
            "inventory.services.set_tags.deliver_sale_safely"
        ) as deliver:
            sale = self.sale(quantity=2, note="Counter sale")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 3)
        self.assertEqual(sale.remaining_quantity, 3)
        self.assertEqual(sale.sold_by, self.user)
        self.assertEqual(sale.notification_context["ebms_invoice_number"], "INV456")
        self.assertEqual(sale.note, "Counter sale")
        deliver.assert_called_once_with(sale.pk)

    def test_oversell_zero_negative_fractional_and_unknown_rejected(self):
        for quantity in [0, -1, 6, 1.5, True]:
            with self.assertRaises(ValidationError):
                self.sale(quantity=quantity)
        self.item.quantity_confirmed = False
        self.item.save()
        with self.assertRaises(ValidationError):
            self.sale()
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 5)
        self.assertFalse(SetTagSale.objects.exists())

    def test_duplicate_submit_does_not_decrement_twice(self):
        key = uuid.uuid4()
        first = self.sale(submission_key=key)
        second = self.sale(submission_key=key)
        self.assertEqual(first.pk, second.pk)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 4)
        with self.assertRaises(ValidationError):
            self.sale(quantity=2, submission_key=key)

    @patch(
        "inventory.services.set_tags.resolve_operational_smtp_sender",
        return_value=SENDER,
    )
    def test_email_contents_fallback_links_snapshot_and_idempotence(self, sender):
        sale = self.sale(quantity=2)
        self.item.quantity_available = 1
        self.item.description = "Changed later"
        self.item.save()
        delivery = send_sale_notification(sale)
        self.assertEqual(delivery.status, "sent")
        self.assertEqual(delivery.event_type, "set_tag_sold")
        message = mail.outbox[0]
        self.assertEqual(message.subject, "Sold: Pillow, 3 remaining")
        for text in [
            "PO123",
            "INV456",
            "Blue",
            "25.00%",
            self.collection.source_link,
            "Quantity sold: 2",
        ]:
            self.assertIn(text, message.body)
        self.assertNotIn("/inventory/", message.body)
        self.assertNotIn("Changed later", message.body)
        self.assertIn("INV456", message.alternatives[0].content)
        send_sale_notification(sale)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(OperationalEmailAttempt.objects.count(), 1)

    @patch(
        "inventory.services.set_tags.resolve_operational_smtp_sender",
        return_value=SENDER,
    )
    def test_bulk_only_notifies_at_zero(self, sender):
        self.item.notification_mode = SetTagItem.NotificationMode.SOLD_OUT
        self.item.save()
        first = self.sale(quantity=4)
        self.assertEqual(send_sale_notification(first).status, "skipped")
        sender.assert_not_called()
        last = self.sale()
        self.assertEqual(send_sale_notification(last).status, "sent")
        self.assertEqual(mail.outbox[0].subject, "SOLD OUT: Pillow")
        self.assertIn("Remove from", mail.outbox[0].body)
        self.assertEqual(len(mail.outbox), 1)

    @patch(
        "inventory.services.set_tags.resolve_operational_smtp_sender",
        return_value=SENDER,
    )
    def test_failed_send_retries_without_reselling(self, sender):
        sale = self.sale()
        with patch(
            "inventory.services.set_tags.send_operational_email",
            return_value=(False, 0, "SMTP down", {}),
        ):
            self.assertEqual(send_sale_notification(sale).status, "failed")
        self.assertEqual(send_sale_notification(sale).status, "sent")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 4)
        self.assertEqual(SetTagSale.objects.count(), 1)

    @patch(
        "inventory.services.set_tags.resolve_operational_smtp_sender",
        return_value=SENDER,
    )
    def test_empty_recipient_list_is_logged(self, sender):
        SetTagEmailRecipient.objects.all().delete()
        delivery = send_sale_notification(self.sale())
        self.assertEqual(delivery.status, "failed")
        self.assertIn("No Set Tag", delivery.error)
        self.assertEqual(OperationalEmailAttempt.objects.get().status, "failed")

    @patch(
        "inventory.services.set_tags.resolve_operational_smtp_sender",
        return_value=SENDER,
    )
    def test_item_test_send_needs_no_real_sale(self, sender):
        delivery = send_item_test_email(self.item, user=self.user)
        self.assertEqual(delivery.status, "sent")
        self.assertTrue(delivery.event_key.startswith("set_tag_test:"))
        self.assertFalse(SetTagSale.objects.exists())
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 5)
        self.assertIn("TEST", mail.outbox[0].subject)

    @patch(
        "inventory.services.set_tags.send_sale_notification",
        side_effect=RuntimeError("Unavailable"),
    )
    def test_notification_exception_cannot_undo_sale(self, send):
        with self.assertLogs(
            "inventory.services.set_tags", level="ERROR"
        ), self.captureOnCommitCallbacks(execute=True):
            sale = self.sale()
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 4)
        self.assertTrue(SetTagSale.objects.filter(pk=sale.pk).exists())

    @override_settings(
        CROSSCUT_SMTP_TEST_RECIPIENT="test@example.com",
        FEATURE_FLAGS={"ntfy_set_tag_sold_notifications": True},
        NTFY_TEST_TOPIC="test_topic",
        NTFY_SET_TAG_TOPIC="production_set_tags",
    )
    @patch("inventory.services.operational_notifications.requests.post")
    @patch(
        "inventory.services.set_tags.resolve_operational_smtp_sender",
        return_value=SENDER,
    )
    def test_test_send_isolated_and_no_stock_changes(self, sender, post):
        sale = self.sale()
        delivery = send_sale_notification(sale, is_test=True)
        self.assertEqual(delivery.status, "sent")
        self.assertTrue(delivery.event_key.startswith("set_tag_test:"))
        self.assertEqual(mail.outbox[0].to, ["test@example.com"])
        self.assertIn("TEST", mail.outbox[0].subject)
        self.assertIn("/test_topic", post.call_args.args[0])
        self.assertNotIn("production_set_tags", post.call_args.args[0])
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 4)
        self.assertEqual(SetTagSale.objects.count(), 1)

    def test_logged_in_nonstaff_can_sell(self):
        url = reverse("set_tag_detail", args=[self.item.pk])
        response = self.client.get(url)
        self.assertContains(response, "Mark sold")
        key = response.context["form"].initial["submission_key"]
        with self.captureOnCommitCallbacks(execute=True), patch(
            "inventory.services.set_tags.deliver_sale_safely"
        ):
            response = self.client.post(
                url, {"quantity": 2, "submission_key": key, "note": "Sold in store"}
            )
        self.assertRedirects(response, url)
        self.assertEqual(SetTagSale.objects.get().quantity, 2)
        self.assertEqual(self.client.get(reverse("set_tag_add")).status_code, 403)

    def test_auth_required_and_get_does_not_sell(self):
        self.client.logout()
        for url in [
            reverse("set_tag_list"),
            reverse("set_tag_add"),
            reverse("set_tag_detail", args=[self.item.pk]),
            reverse("set_tag_edit", args=[self.item.pk]),
        ]:
            self.assertEqual(self.client.get(url).status_code, 302)
            self.assertEqual(self.client.post(url, {"quantity": 1}).status_code, 302)
        self.assertFalse(SetTagSale.objects.exists())

    def test_list_search_filters_and_detail_history(self):
        self.assertContains(
            self.client.get(reverse("set_tag_list"), {"q": "INV456"}), "Pillow"
        )
        self.assertNotContains(
            self.client.get(reverse("set_tag_list"), {"q": "missing"}), "PILLOW-1"
        )
        self.sale(quantity=5)
        self.assertContains(
            self.client.get(reverse("set_tag_list"), {"state": "sold"}), "Sold out"
        )
        self.assertContains(
            self.client.get(reverse("set_tag_detail", args=[self.item.pk])),
            "Sale history",
        )

    def test_csrf_required(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(
            client.post(
                reverse("set_tag_detail", args=[self.item.pk]),
                {"quantity": 1, "submission_key": uuid.uuid4()},
            ).status_code,
            403,
        )

    def test_staff_can_edit_both_references_and_optional_link(self):
        self.user.is_staff = True
        self.user.save()
        response = self.client.post(
            reverse("set_tag_add"),
            {
                "description": "Furniture set",
                "quantity_available": 1,
                "quantity_confirmed": "on",
                "notification_mode": "every_sale",
                "ebms_po_number": "PO-A",
                "ebms_invoice_number": "INV-B",
            },
        )
        self.assertEqual(response.status_code, 302)
        item = SetTagItem.objects.get(description="Furniture set")
        self.assertEqual(
            (item.ebms_po_number, item.ebms_invoice_number), ("PO-A", "INV-B")
        )
        self.assertEqual(item.marketing_link, "")

    def test_item_resource_links_create_edit_clear_and_validate(self):
        self.user.is_staff = True
        self.user.save()
        add_url = reverse("set_tag_add")
        data = self.item_edit_data("")
        data.update(
            product_url="https://example.com/product?a=1&b=2",
            photos_url="https://drive.google.com/drive/folders/photos",
        )
        response = self.client.post(add_url, data)
        self.assertEqual(response.status_code, 302)
        item = SetTagItem.objects.get(description=data["description"])
        self.assertEqual(item.product_url, data["product_url"])
        self.assertEqual(item.photos_url, data["photos_url"])
        detail = self.client.get(response.url)
        self.assertContains(detail, 'href="https://example.com/product?a=1&amp;b=2"')
        self.assertContains(detail, "Open google drive photos")
        edit_url = reverse("set_tag_edit", args=[item.pk])
        edit = self.client.get(edit_url)
        self.assertEqual(edit.context["form"].initial["photos_url"], data["photos_url"])
        data["edit_version"] = edit.context["form"].initial["edit_version"]
        for field in ("product_url", "photos_url"):
            for invalid in (
                "javascript:alert(1)",
                "data:text/html,hello",
                "ftp://example.com/a",
                "https://",
                "not a url",
            ):
                bad = dict(data, **{field: invalid})
                response = self.client.post(edit_url, bad)
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
                item.refresh_from_db()
                self.assertEqual(item.product_url, data["product_url"])
                self.assertEqual(item.photos_url, data["photos_url"])
        data.update(product_url="http://example.com/new", photos_url="")
        self.assertEqual(self.client.post(edit_url, data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.product_url, data["product_url"])
        self.assertEqual(item.photos_url, "")
        self.assertEqual(item.quantity_available, 5)
        self.assertFalse(item.sales.exists())
        data.update(edit_version=item.updated_at.isoformat(), product_url="")
        self.assertEqual(self.client.post(edit_url, data).status_code, 302)
        self.assertNotContains(
            self.client.get(reverse("set_tag_detail", args=[item.pk])),
            "Open product page",
        )

    def test_unsafe_programmatic_resource_links_are_not_rendered(self):
        self.item.product_url = "javascript:alert(1)"
        self.item.photos_url = "ftp://example.com/photos"
        self.item.save()
        response = self.client.get(reverse("set_tag_detail", args=[self.item.pk]))
        self.assertNotContains(response, "javascript:")
        self.assertNotContains(response, "ftp://")

    def item_edit_data(self, version):
        return {
            "description": "Updated pillow description",
            "quantity_available": 5,
            "quantity_confirmed": "on",
            "notification_mode": "every_sale",
            "edit_version": version,
        }

    def test_stale_item_edit_cannot_restore_stock(self):
        self.user.is_staff = True
        self.user.save()
        url = reverse("set_tag_edit", args=[self.item.pk])
        version = self.client.get(url).context["form"].initial["edit_version"]
        self.sale(quantity=2)
        response = self.client.post(url, self.item_edit_data(version))
        self.assertContains(response, "This item changed while you were editing")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 3)
        self.assertEqual(self.item.description, "Pillow")

    def test_sale_after_edit_validation_cannot_be_overwritten(self):
        version = self.item.updated_at.isoformat()
        form = SetTagItemForm(self.item_edit_data(version), instance=self.item)
        self.assertTrue(form.is_valid(), form.errors)
        self.sale(quantity=2)
        with self.assertRaises(ValidationError):
            form.save()
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 3)

    def test_fresh_edit_saves_references_and_stock_adjustments(self):
        form = SetTagItemForm(
            self.item_edit_data(self.item.updated_at.isoformat()), instance=self.item
        )
        self.assertTrue(form.is_valid(), form.errors)
        result = form.save()
        self.assertEqual(result.description, "Updated pillow description")
        self.assertEqual(result.quantity_available, 5)

    def test_admin_item_edit_also_rejects_stale_stock(self):
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        url = reverse("admin:inventory_settagitem_change", args=[self.item.pk])
        response = self.client.get(url)
        version = response.context["adminform"].form.initial["edit_version"]
        self.sale(quantity=2)
        response = self.client.post(url, self.item_edit_data(version))
        self.assertContains(response, "This item changed while you were editing")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 3)

    def test_admin_fresh_item_edit_saves(self):
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        url = reverse("admin:inventory_settagitem_change", args=[self.item.pk])
        response = self.client.get(url)
        version = response.context["adminform"].form.initial["edit_version"]
        response = self.client.post(url, self.item_edit_data(version))
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.description, "Updated pillow description")

    def test_external_links_exclude_local_crosscut(self):
        for link in [
            "http://127.0.0.1:8000/inventory/",
            "http://192.168.1.4/",
            "http://crosscut.example.com/",
            "http://host.local/",
            "javascript:alert(1)",
        ]:
            self.assertEqual(external_link(link), "")
        self.assertEqual(
            external_link("https://greenacres.info/product/1"),
            "https://greenacres.info/product/1",
        )

    @patch("inventory.services.set_tags.time.sleep")
    @patch(
        "inventory.services.set_tags._record_sale_once",
        side_effect=OperationalError("database is locked"),
    )
    def test_persistent_sqlite_lock_returns_a_retryable_form_error(self, save, sleep):
        with self.assertRaisesMessage(ValidationError, "Try recording this sale again"):
            self.sale()
        self.assertEqual(save.call_count, 5)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity_available, 5)


class SetTagConcurrentSaleTests(TransactionTestCase):
    def test_simultaneous_sqlite_sales_both_commit_without_overselling(self):
        if connection.vendor != "sqlite":
            self.skipTest("SQLite writer contention regression")
        user = User.objects.create_user("concurrent-sales")
        item = SetTagItem.objects.create(
            description="Bulk cushions", quantity_available=4
        )
        ready = threading.Barrier(2)
        thread_state = threading.local()
        original_update = QuerySet.update

        def synchronize_first_update(queryset, **kwargs):
            if (
                queryset.model is SetTagItem
                and "quantity_available" in kwargs
                and not getattr(thread_state, "ready", False)
            ):
                thread_state.ready = True
                ready.wait(timeout=5)
            return original_update(queryset, **kwargs)

        def sell():
            close_old_connections()
            try:
                return record_sale(
                    item_id=item.pk, quantity=2, user=user, submission_key=uuid.uuid4()
                ).pk
            finally:
                connection.close()

        with patch.object(QuerySet, "update", synchronize_first_update), patch(
            "inventory.services.set_tags.deliver_sale_safely"
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(sell) for _ in range(2)]
                results = [future.result(timeout=10) for future in futures]
        self.assertEqual(len(set(results)), 2)
        item.refresh_from_db()
        self.assertEqual(item.quantity_available, 0)
        self.assertEqual(SetTagSale.objects.filter(item=item).count(), 2)
        self.assertEqual(
            sorted(SetTagSale.objects.values_list("remaining_quantity", flat=True)),
            [0, 2],
        )


class SetTagImportTests(TestCase):
    def row(self, **values):
        return {
            "Item #": "SKU",
            "Description": "Chair",
            "Stock - Marietta": "2",
            "Percentage off": "60% Off Retail",
            "Category": "300",
            **values,
        }

    def test_cleanup_invoice_previously_sold_and_unknown_stock(self):
        row = parse_row(self.row(**{"Item #": "Invoice # 765736"}))
        self.assertEqual(row["ebms_invoice_number"], "765736")
        self.assertEqual(row["item_number"], "")
        self.assertEqual(row["discount_percent"], 60)
        self.assertNotIn("category", row)
        self.assertEqual(row["notification_mode"], "sold_out")
        row = parse_row(
            self.row(**{"Stock - Marietta": "", "Location": "Previously Sold"})
        )
        self.assertEqual(
            (row["quantity_available"], row["quantity_confirmed"]), (0, True)
        )
        row = parse_row(self.row(**{"Item #": "", "Stock - Marietta": ""}))
        self.assertEqual(
            (row["quantity_available"], row["quantity_confirmed"]), (0, False)
        )

    def test_bad_stock_discount_rejected(self):
        for field, value in [
            ("Stock - Marietta", "-1"),
            ("Stock - Marietta", "1.5"),
            ("Percentage off", "120%"),
            ("Percentage off", "unknown"),
        ]:
            with self.assertRaises(ValueError):
                parse_row(self.row(**{field: value}))

    def write_csv(self, directory, rows):
        filename = Path(directory) / "marketing.csv"
        with filename.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        return str(filename)

    def test_command_idempotent_dry_run_and_does_not_restore_sold_stock(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = self.write_csv(directory, [self.row()])
            call_command(
                "import_set_tags",
                filename,
                collection="Holiday",
                dry_run=True,
                stdout=StringIO(),
            )
            self.assertFalse(SetTagItem.objects.exists())
            call_command(
                "import_set_tags", filename, collection="Holiday", stdout=StringIO()
            )
            item = SetTagItem.objects.get()
            item.quantity_available = 1
            item.save()
            call_command(
                "import_set_tags", filename, collection="Holiday", stdout=StringIO()
            )
            self.assertEqual(SetTagItem.objects.get().quantity_available, 1)
            self.assertFalse(SetTagSale.objects.exists())

    def test_invalid_import_rolls_back_all_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = self.write_csv(
                directory, [self.row(), self.row(**{"Stock - Marietta": "-2"})]
            )
            with self.assertRaises(CommandError):
                call_command(
                    "import_set_tags", filename, collection="Bad", stdout=StringIO()
                )
            self.assertFalse(SetTagItem.objects.exists())
            self.assertFalse(SetTagCollection.objects.exists())
