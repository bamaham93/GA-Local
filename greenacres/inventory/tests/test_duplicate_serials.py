from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from inventory.models import ShadeStructure, Shed
from notifications.models import Notification


def _make_shed(serial, status=Shed.Status.WISH_LIST):
    return Shed.objects.create(
        serial=serial,
        width=Shed.Width.W10,
        length=Shed.Length.L12,
        style=Shed.Style.MONTEREY,
        siding_painted=True,
        siding_color=Shed.Color.WHITE,
        trim_color=Shed.Color.BLACK,
        roofing_color=Shed.RoofingColor.DUAL_BLACK,
        status=status,
    )


def _make_structure(serial):
    return ShadeStructure.objects.create(
        serial=serial,
        width="10",
        length="12",
        structure_style=ShadeStructure.StructureStyle.PAVILION,
        shape=ShadeStructure.Shape.RECTANGLE,
    )


class DuplicateSerialNotificationTests(TestCase):
    def test_duplicate_shed_serial_is_allowed_and_flagged(self):
        first = _make_shed("DUP-LS")
        second = _make_shed("dup-ls")

        self.assertEqual(Shed.objects.filter(serial="DUP-LS").count(), 2)
        notifications = Notification.objects.filter(
            category__startswith="duplicate_serial_",
            dismissed=False,
            severity=Notification.Severity.WARNING,
        )
        self.assertEqual(notifications.count(), 2)
        self.assertTrue(
            all(
                "Review and change one of the serial numbers" in n.message
                for n in notifications
            )
        )

        second.serial = "DUP-LS-2"
        second.save()

        self.assertFalse(
            Notification.objects.filter(
                category__startswith="duplicate_serial_",
                dismissed=False,
                object_id__in=[first.pk, second.pk],
            ).exists()
        )

    def test_cross_model_duplicate_serial_is_flagged(self):
        shed = _make_shed("CROSS001")
        structure = _make_structure("cross001")

        self.assertEqual(structure.serial, "CROSS001")
        self.assertEqual(
            Notification.objects.filter(
                category__startswith="duplicate_serial_",
                dismissed=False,
                severity=Notification.Severity.WARNING,
            ).count(),
            2,
        )

        shed_notification = Notification.objects.get(
            category=f"duplicate_serial_shed_{shed.pk}", dismissed=False
        )
        self.assertIn("Shade structure CROSS001", shed_notification.message)


class DuplicateSerialViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.user = User.objects.create_user(username="manager", password="pass")

    def setUp(self):
        self.client.force_login(self.user)

    def test_wishlist_page_marks_duplicate_shed_serials(self):
        first = _make_shed("VIEWDUP")
        second = _make_shed("VIEWDUP")

        response = self.client.get(reverse("wishlist"))

        self.assertEqual(response.status_code, 200)
        sheds_by_id = {shed.id: shed for shed in response.context["shed_list"]}
        self.assertEqual(sheds_by_id[first.id].duplicate_serial_conflicts, [second])
        self.assertEqual(sheds_by_id[second.id].duplicate_serial_conflicts, [first])
        self.assertContains(response, "Duplicate serial", count=2)

    def test_shade_structures_page_marks_duplicate_serials(self):
        first = _make_structure("CLDUP001")
        second = _make_structure("CLDUP001")

        response = self.client.get(reverse("shade_structures"))

        self.assertEqual(response.status_code, 200)
        structures_by_id = {
            structure.id: structure for structure in response.context["structures"]
        }
        self.assertEqual(
            structures_by_id[first.id].duplicate_serial_conflicts, [second]
        )
        self.assertEqual(
            structures_by_id[second.id].duplicate_serial_conflicts, [first]
        )
        self.assertContains(response, "Duplicate serial", count=2)
