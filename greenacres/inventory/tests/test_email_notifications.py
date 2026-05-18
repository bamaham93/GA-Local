# inventory/tests/test_email_notifications.py
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from inventory.models import Shed


class SoldEmailNotificationTests(TestCase):
    """
    Test email notifications for shed status changes to SOLD.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="tester", password="x")

    def make_shed(self, **overrides):
        """Create a minimal valid Shed."""
        defaults = dict(
            serial="TST123",
            customer_code="GAGA",
            width=Shed.Width.W10,
            length=Shed.Length.L16,
            style=Shed.Style.MONTEREY,
            siding_painted=True,
            siding_color=Shed.Color.WHITE,
            trim_color=Shed.Color.BLACK,
            roofing_color=Shed.RoofingColor.DUAL_BLACK,
            status=Shed.Status.ORDERED,
        )
        defaults.update(overrides)
        return Shed.objects.create(**defaults)

    def test_no_email_when_receiving_customer_shed_ordered_to_sold(self):
        """
        When a customer shed is received (ORDERED -> SOLD), no email should be sent.
        This is just logistics, not a sale event.
        """
        # Create a customer shed (not GAGA)
        shed = self.make_shed(
            serial="CUST001",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
        )

        # Clear any emails from creation
        mail.outbox = []

        # Simulate receive workflow: ORDERED -> SOLD
        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        # No email should have been sent
        self.assertEqual(len(mail.outbox), 0)

    def test_email_sent_when_selling_inventory_shed(self):
        """
        When an inventory shed is sold (INVENTORY -> SOLD), an email should be sent.
        This is an actual sale event that marketing should know about.
        """
        # Create an inventory shed (GAGA)
        shed = self.make_shed(
            serial="INV001",
            customer_code="GAGA",
            status=Shed.Status.INVENTORY,
        )

        # Clear any emails from creation
        mail.outbox = []

        # Simulate selling an inventory shed: INVENTORY -> SOLD
        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        # Email should have been sent
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("sold", mail.outbox[0].subject.lower())
        self.assertIn(shed.serial, mail.outbox[0].subject)

    def test_email_sent_when_selling_to_order_shed(self):
        """
        When a TO_ORDER shed is sold (TO_ORDER -> SOLD), an email should be sent.
        """
        shed = self.make_shed(
            serial="TO001",
            customer_code="ACME",
            status=Shed.Status.TO_ORDER,
        )

        mail.outbox = []

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        # Email should have been sent
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("sold", mail.outbox[0].subject.lower())

    def test_no_email_when_shed_already_sold(self):
        """
        When a shed is already sold and saved again, no email should be sent.
        """
        shed = self.make_shed(
            serial="SOLD001",
            customer_code="ACME",
            status=Shed.Status.SOLD,
        )

        mail.outbox = []

        # Resave without changing status
        shed.serial = "SOLD001-UPDATED"
        shed.save()

        # No email should have been sent
        self.assertEqual(len(mail.outbox), 0)

    def test_no_email_on_new_shed_creation(self):
        """
        When creating a new shed with SOLD status, no email should be sent.
        """
        mail.outbox = []

        # Create new shed directly as SOLD
        self.make_shed(
            serial="NEW001",
            customer_code="ACME",
            status=Shed.Status.SOLD,
        )

        # No email should have been sent
        self.assertEqual(len(mail.outbox), 0)

    def test_email_contains_correct_information(self):
        """
        Verify that the email contains the correct shed information.
        """
        shed = self.make_shed(
            serial="INV123",
            customer_code="TEST-CUSTOMER",
            status=Shed.Status.INVENTORY,
            website_url="https://www.greenacresoutdoor.com/sheds/inv123/",
            website_image_url="https://www.greenacresoutdoor.com/images/inv123.jpg",
        )

        mail.outbox = []

        shed.status = Shed.Status.SOLD
        shed._status_changed_by = self.user
        shed.save()

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]

        # Check subject
        self.assertIn("INV123", email.subject)

        # Check body contains shed info
        body = email.body
        self.assertIn("INV123", body)
        self.assertIn("Size / Style: 10x16 Monterey", body)
        self.assertIn("- Siding: White", body)
        self.assertIn("- Trim: Black", body)
        self.assertIn("- Roof: Dual Black", body)
        self.assertIn(
            "Website Listing: https://www.greenacresoutdoor.com/sheds/inv123/", body
        )
        self.assertIn(
            "Thumbnail: https://www.greenacresoutdoor.com/images/inv123.jpg", body
        )

        # Check HTML alternative exists
        self.assertEqual(len(email.alternatives), 1)
        html_content = email.alternatives[0][0]
        self.assertIn("INV123", html_content)
        self.assertIn("10x16 Monterey", html_content)
        self.assertIn("Siding", html_content)
        self.assertIn("White", html_content)
        self.assertIn("https://www.greenacresoutdoor.com/sheds/inv123/", html_content)
        self.assertIn(
            "https://www.greenacresoutdoor.com/images/inv123.jpg", html_content
        )

    def test_no_email_when_changing_from_sold_to_other_status(self):
        """
        When changing FROM sold to another status, no email should be sent.
        """
        shed = self.make_shed(
            serial="BACK001",
            customer_code="ACME",
            status=Shed.Status.SOLD,
        )

        mail.outbox = []

        # Change from SOLD to INVENTORY (unlikely scenario, but testing)
        shed.status = Shed.Status.INVENTORY
        shed._status_changed_by = self.user
        shed.save()

        # No email should have been sent
        self.assertEqual(len(mail.outbox), 0)
