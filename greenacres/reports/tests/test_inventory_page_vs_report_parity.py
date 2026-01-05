from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from inventory.models import Shed  # adjust import if needed


class InventoryExtraSmokeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.client = Client()
        self.user = User.objects.create(username="inv_admin")
        self.client.force_login(self.user)

    def test_pdf_endpoint_sanity(self):
        r = self.client.get("/reports/inventory/pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("application/pdf", r["Content-Type"])
        # Non-trivial PDF size (ensures something rendered)
        self.assertGreater(len(r.content), 500)

    def test_row_count_matches_queryset(self):
        r = self.client.get("/inventory/")
        html = r.content.decode("utf-8", errors="ignore")
        # Count rows by <tbody><tr> occurrences
        rows_in_table = html.count("<tr>")
        # There are 1 header row(s) in the page’s first table; subtract them.
        # If you ever add more header rows, bump this number.
        data_rows = rows_in_table - 1
        expected = Shed.objects.filter(status__iexact="inv").count()
        self.assertEqual(
            data_rows, expected, "HTML table row count should match inventory queryset"
        )

    def test_anonymous_is_redirected(self):
        self.client.logout()
        r = self.client.get("/inventory/", follow=False)
        self.assertIn(r.status_code, (302, 301))
        self.assertIn("/accounts/login", r.headers.get("Location", ""))
