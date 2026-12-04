from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from todo.models import CashAudit


class CashAuditManagementViewsTest(TestCase):
    def setUp(self):
        management_group, _ = Group.objects.get_or_create(name="Management")
        self.manager = User.objects.create_user(username="cash-manager", password="pw")
        self.manager.groups.add(management_group)
        self.regular_user = User.objects.create_user(
            username="cash-staff", password="pw"
        )

    def create_audit(self, **overrides):
        data = {
            "user": self.manager,
            "counts": {"20": 2, "1": 3, "0.25": 4, "0.10": 5, "0.05": 6, "0.01": 7},
            "subtotals": {"20": "40.00", "1": "3.00"},
            "total": Decimal("44.87"),
            "ebms_balance": Decimal("45.87"),
            "difference": Decimal("-1.00"),
            "notes": "Counted and verified.",
        }
        data.update(overrides)
        return CashAudit.objects.create(**data)

    def test_list_and_detail_require_management_group(self):
        audit = self.create_audit()
        list_url = reverse("management:cash_audit_list")
        detail_url = reverse("management:cash_audit_detail", args=[audit.pk])

        self.client.force_login(self.regular_user)
        self.assertEqual(self.client.get(list_url).status_code, 403)
        self.assertEqual(self.client.get(detail_url).status_code, 403)

        self.client.logout()
        self.assertEqual(self.client.get(list_url).status_code, 302)
        self.assertEqual(self.client.get(detail_url).status_code, 302)

    def test_list_is_newest_first_and_shows_cash_counts_and_difference(self):
        older = self.create_audit()
        newer = self.create_audit(total=Decimal("20.00"), difference=Decimal("2.00"))

        self.client.force_login(self.manager)
        response = self.client.get(reverse("management:cash_audit_list"))

        self.assertEqual(response.status_code, 200)
        rows = list(response.context["page_obj"].object_list)
        self.assertEqual([audit.pk for audit in rows], [newer.pk, older.pk])
        self.assertContains(response, "Cash Drawer Audit Summary")
        self.assertContains(response, "Cash Drawer Audits")
        self.assertContains(response, "Cash Counted")
        self.assertContains(response, "$44.87")
        self.assertContains(response, "-$1.00")
        self.assertContains(response, "+$2.00")
        self.assertContains(response, 'data-cash-audit-print="audit-list-printable"')
        self.assertContains(
            response, f'data-cash-audit-print="audit-report-printable-{older.pk}"'
        )

    def test_list_is_paginated(self):
        audits = [self.create_audit() for _ in range(26)]
        self.client.force_login(self.manager)

        first_page = self.client.get(reverse("management:cash_audit_list"))
        second_page = self.client.get(
            reverse("management:cash_audit_list"), {"page": 2}
        )

        self.assertEqual(first_page.context["page_obj"].paginator.per_page, 25)
        self.assertEqual(len(first_page.context["page_obj"].object_list), 25)
        self.assertEqual(len(second_page.context["page_obj"].object_list), 1)
        self.assertEqual(
            second_page.context["page_obj"].object_list[0].pk, audits[0].pk
        )

    def test_detail_shows_full_report_and_print_action(self):
        audit = self.create_audit()
        self.client.force_login(self.manager)

        response = self.client.get(
            reverse("management:cash_audit_detail", args=[audit.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cash Drawer Audit Report")
        self.assertContains(response, "Cash Counted")
        self.assertContains(response, "EBMS System Balance")
        self.assertContains(response, "Cash Short")
        self.assertContains(response, "Counted and verified.")
        self.assertContains(response, "Quarters ($0.25)")
        self.assertContains(response, 'data-cash-audit-print="audit-report-printable"')

    def test_list_and_detail_are_read_only(self):
        audit = self.create_audit()
        self.client.force_login(self.manager)

        list_response = self.client.post(reverse("management:cash_audit_list"))
        detail_response = self.client.post(
            reverse("management:cash_audit_detail", args=[audit.pk])
        )

        self.assertEqual(list_response.status_code, 405)
        self.assertEqual(detail_response.status_code, 405)
