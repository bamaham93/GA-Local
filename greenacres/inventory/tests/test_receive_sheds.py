# inventory/tests/test_receive_shed.py
from datetime import date

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from inventory.models import (
    ChecklistTemplate,
    ChecklistTemplateAssignment,
    ChecklistVariant,
    Shed,
    ShedStatusLog,
    TruckLoad,
)


class ReceiveShedViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # A simple user we can log in as for all tests
        cls.user = User.objects.create_user(username="tester", password="x")

    def setUp(self):
        self.client.force_login(self.user)

    # ---------- helpers ----------
    def make_shed(self, **overrides) -> Shed:
        """Create a minimal valid Shed with your enums/required fields."""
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

    def post_receive(self, shed_id: int):
        """POST to the receive endpoint, include a referer so the view can redirect."""
        url = reverse("receive_shed", kwargs={"shed_id": shed_id})
        return self.client.post(url, HTTP_REFERER=reverse("wishlist"))

    # ---------- tests ----------
    def test_gaga_routes_to_inventory_and_logs(self):
        shed = self.make_shed(
            serial="INV001", customer_code="  gAgA  "
        )  # whitespace + case-insensitive

        resp = self.post_receive(shed.id)
        self.assertIn(resp.status_code, (301, 302))

        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.INVENTORY)

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.ORDERED)
        self.assertEqual(log.new_status, Shed.Status.INVENTORY)
        self.assertEqual(log.changed_by, self.user)

    def test_non_gaga_routes_to_sold_and_logs(self):
        shed = self.make_shed(serial="SOLD001", customer_code="ACME")

        self.post_receive(shed.id)
        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.SOLD)

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.ORDERED)
        self.assertEqual(log.new_status, Shed.Status.SOLD)

    def test_blank_customer_code_routes_to_sold(self):
        shed = self.make_shed(serial="SOLD002", customer_code=None)

        self.post_receive(shed.id)
        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.SOLD)

    def test_idempotent_when_not_receivable_no_log_created(self):
        """If the shed is already non-receivable (e.g., in Inventory), do nothing and don't log."""
        shed = self.make_shed(
            serial="ALREADYINV", status=Shed.Status.INVENTORY, customer_code="GAGA"
        )
        before = ShedStatusLog.objects.filter(shed=shed).count()

        resp = self.post_receive(shed.id)
        self.assertIn(resp.status_code, (301, 302))

        shed.refresh_from_db()
        after = ShedStatusLog.objects.filter(shed=shed).count()
        self.assertEqual(shed.status, Shed.Status.INVENTORY)
        self.assertEqual(after, before)

    def test_to_order_is_not_receivable(self):
        """Matches the current view behavior: only ORDERED is receivable right now."""
        shed = self.make_shed(
            serial="TOORD01", status=Shed.Status.TO_ORDER, customer_code="GAGA"
        )
        before_status = shed.status

        self.post_receive(shed.id)
        shed.refresh_from_db()
        self.assertEqual(shed.status, before_status)  # unchanged
        self.assertFalse(ShedStatusLog.objects.filter(shed=shed).exists())

    def test_marks_truckload_received_when_last_shed_is_done(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date.today()
        )
        # Only one outstanding shed on this load
        shed = self.make_shed(
            serial="LOAD001",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
            load=load,
        )

        self.assertIsNone(load.received_date)

        self.post_receive(shed.id)
        shed.refresh_from_db()
        load.refresh_from_db()

        self.assertEqual(shed.status, Shed.Status.SOLD)
        self.assertIsNotNone(
            load.received_date
        )  # set when last outstanding shed got received

    def test_contained_kit_keeps_load_open_until_received(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=9, pickup_date=date.today()
        )
        container = self.make_shed(
            serial="INV009A",
            status=Shed.Status.ORDERED,
            load=load,
        )
        contained_kit = self.make_shed(
            serial="INV009K",
            status=Shed.Status.ORDERED,
            load=None,
            kit_width="8",
            kit_length="12",
            contained_in_shed=container,
        )

        self.post_receive(container.id)
        load.refresh_from_db()
        contained_kit.refresh_from_db()
        self.assertIsNone(load.received_date)
        self.assertEqual(contained_kit.status, Shed.Status.ORDERED)

        self.post_receive(contained_kit.id)
        load.refresh_from_db()
        contained_kit.refresh_from_db()
        self.assertEqual(contained_kit.status, Shed.Status.INVENTORY)
        self.assertEqual(load.received_date, date.today())

    def test_does_not_mark_load_received_if_others_outstanding(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=2, pickup_date=date.today()
        )
        # Two sheds; after receiving one, the other is still ORDERED → load not marked received
        s1 = self.make_shed(
            serial="LOAD002A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        _s2 = self.make_shed(
            serial="LOAD002B",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
            load=load,
        )

        self.post_receive(s1.id)
        load.refresh_from_db()
        self.assertIsNone(load.received_date)


class ReceiveLoadViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="tester", password="x")

    def setUp(self):
        self.client.force_login(self.user)

    # ---------- helpers ----------
    def make_shed(self, **overrides) -> Shed:
        """Create a minimal valid Shed with your enums/required fields."""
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

    def post_receive_load(self, load_id: int):
        """POST to the receive_load endpoint."""
        url = reverse("receive_load", kwargs={"load_id": load_id})
        return self.client.post(url, HTTP_REFERER=reverse("loads"))

    # ---------- tests ----------
    def test_receive_load_assigns_stock_checklist_to_inventory_sheds(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=12, pickup_date=date.today()
        )
        template = ChecklistTemplate.objects.create(
            name="Stock Shed",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.MONTEREY,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )
        inventory_shed = self.make_shed(
            serial="LOAD012A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        sold_shed = self.make_shed(
            serial="LOAD012B",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
            load=load,
        )

        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        inventory_shed.refresh_from_db()
        sold_shed.refresh_from_db()
        self.assertEqual(inventory_shed.status, Shed.Status.INVENTORY)
        self.assertEqual(sold_shed.status, Shed.Status.SOLD)

        assignment = ChecklistTemplateAssignment.objects.get(
            template=template,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=inventory_shed.id,
        )
        self.assertEqual(assignment.created_by, self.user)
        self.assertFalse(
            ChecklistTemplateAssignment.objects.filter(
                template=template,
                content_type=ContentType.objects.get_for_model(Shed),
                object_id=sold_shed.id,
            ).exists()
        )

    def test_receive_load_does_not_duplicate_existing_stock_checklist_assignment(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=13, pickup_date=date.today()
        )
        template = ChecklistTemplate.objects.create(
            name="Stock Shed",
            target_type=ChecklistTemplate.TargetType.SHED,
            category_key=Shed.Style.MONTEREY,
            checklist_type=ChecklistVariant.STOCK_SHED,
        )
        shed = self.make_shed(
            serial="LOAD013A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        ChecklistTemplateAssignment.objects.create(
            template=template,
            content_type=ContentType.objects.get_for_model(Shed),
            object_id=shed.id,
            created_by=self.user,
        )

        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        self.assertEqual(
            ChecklistTemplateAssignment.objects.filter(
                template=template,
                content_type=ContentType.objects.get_for_model(Shed),
                object_id=shed.id,
            ).count(),
            1,
        )

    def test_receive_load_marks_load_and_all_sheds(self):
        """Test that receiving a load marks the load and all ordered sheds."""
        load = TruckLoad.objects.create(
            year=2025, load_number=1, pickup_date=date.today()
        )
        
        # Create multiple ordered sheds with different customer codes
        shed1 = self.make_shed(
            serial="LOAD001A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        shed2 = self.make_shed(
            serial="LOAD001B",
            customer_code="ACME",
            status=Shed.Status.ORDERED,
            load=load,
        )
        shed3 = self.make_shed(
            serial="LOAD001C",
            customer_code="  gAgA  ",  # test case-insensitive
            status=Shed.Status.ORDERED,
            load=load,
        )

        self.assertIsNone(load.received_date)

        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        # Refresh and check load
        load.refresh_from_db()
        self.assertIsNotNone(load.received_date)
        self.assertEqual(load.received_date, date.today())

        # Check all sheds were processed correctly
        shed1.refresh_from_db()
        shed2.refresh_from_db()
        shed3.refresh_from_db()

        # GAGA should go to inventory
        self.assertEqual(shed1.status, Shed.Status.INVENTORY)
        self.assertEqual(shed3.status, Shed.Status.INVENTORY)
        
        # Other codes should go to sold
        self.assertEqual(shed2.status, Shed.Status.SOLD)

        # Verify logs were created for all sheds (signal creates them)
        log1 = ShedStatusLog.objects.filter(shed=shed1).latest("timestamp")
        self.assertEqual(log1.old_status, Shed.Status.ORDERED)
        self.assertEqual(log1.new_status, Shed.Status.INVENTORY)
        self.assertEqual(log1.changed_by, self.user)

        log2 = ShedStatusLog.objects.filter(shed=shed2).latest("timestamp")
        self.assertEqual(log2.old_status, Shed.Status.ORDERED)
        self.assertEqual(log2.new_status, Shed.Status.SOLD)
        self.assertEqual(log2.changed_by, self.user)

    def test_receive_load_marks_contained_kit_sheds_from_parent_load(self):
        load = TruckLoad.objects.create(
            year=2025, load_number=11, pickup_date=date.today()
        )
        container = self.make_shed(
            serial="LOAD011A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        contained_kit = self.make_shed(
            serial="LOAD011K",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=None,
            kit_width="8",
            kit_length="12",
            contained_in_shed=container,
        )

        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        contained_kit.refresh_from_db()
        self.assertEqual(contained_kit.status, Shed.Status.INVENTORY)
        self.assertTrue(ShedStatusLog.objects.filter(shed=contained_kit).exists())

    def test_receive_load_idempotent_already_received(self):
        """Test that receiving an already-received load is idempotent."""
        # received_date must be >= pickup_date due to constraint
        pickup = date(2025, 1, 10)
        received = date(2025, 1, 15)
        
        load = TruckLoad.objects.create(
            year=2025,
            load_number=2,
            pickup_date=pickup,
            received_date=received,
        )
        
        shed = self.make_shed(
            serial="LOAD002A",
            customer_code="GAGA",
            status=Shed.Status.INVENTORY,  # already processed
            load=load,
        )

        before_count = ShedStatusLog.objects.filter(shed=shed).count()
        
        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        # Load should still have the same received date
        load.refresh_from_db()
        self.assertEqual(load.received_date, received)

        # Shed should remain unchanged
        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.INVENTORY)
        
        # No new logs should be created
        after_count = ShedStatusLog.objects.filter(shed=shed).count()
        self.assertEqual(before_count, after_count)

    def test_receive_load_processes_ordered_and_to_order_sheds(self):
        """Test that ORDERED and TO_ORDER sheds are processed; already-received statuses are not."""
        load = TruckLoad.objects.create(
            year=2025, load_number=3, pickup_date=date.today()
        )

        # Create sheds in various statuses
        shed_ordered = self.make_shed(
            serial="LOAD003A",
            customer_code="GAGA",
            status=Shed.Status.ORDERED,
            load=load,
        )
        shed_to_order = self.make_shed(
            serial="LOAD003D",
            customer_code="GAGA",
            status=Shed.Status.TO_ORDER,
            load=load,
        )
        shed_inventory = self.make_shed(
            serial="LOAD003B",
            customer_code="GAGA",
            status=Shed.Status.INVENTORY,
            load=load,
        )
        shed_sold = self.make_shed(
            serial="LOAD003C",
            customer_code="ACME",
            status=Shed.Status.SOLD,
            load=load,
        )

        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        # Refresh all sheds
        shed_ordered.refresh_from_db()
        shed_to_order.refresh_from_db()
        shed_inventory.refresh_from_db()
        shed_sold.refresh_from_db()

        # ORDERED and TO_ORDER sheds should be received (GAGA → Inventory)
        self.assertEqual(shed_ordered.status, Shed.Status.INVENTORY)
        self.assertEqual(shed_to_order.status, Shed.Status.INVENTORY)
        # Already-received statuses should be unchanged
        self.assertEqual(shed_inventory.status, Shed.Status.INVENTORY)
        self.assertEqual(shed_sold.status, Shed.Status.SOLD)

        # Logs should exist for ordered and to_order sheds only
        self.assertTrue(ShedStatusLog.objects.filter(shed=shed_ordered).exists())
        self.assertTrue(ShedStatusLog.objects.filter(shed=shed_to_order).exists())
        self.assertFalse(ShedStatusLog.objects.filter(shed=shed_inventory).exists())
        self.assertFalse(ShedStatusLog.objects.filter(shed=shed_sold).exists())

    def test_receive_load_to_order_gaga_goes_to_inventory(self):
        """A TO_ORDER GAGA shed on a load is routed to Inventory when the load is received."""
        load = TruckLoad.objects.create(
            year=2025, load_number=6, pickup_date=date.today()
        )
        shed = self.make_shed(
            serial="LOAD006A",
            customer_code="GAGA",
            status=Shed.Status.TO_ORDER,
            load=load,
        )

        self.post_receive_load(load.id)

        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.INVENTORY)

        log = ShedStatusLog.objects.filter(shed=shed).latest("timestamp")
        self.assertEqual(log.old_status, Shed.Status.TO_ORDER)
        self.assertEqual(log.new_status, Shed.Status.INVENTORY)

    def test_receive_load_with_blank_customer_code(self):
        """Test that sheds with blank customer code go to sold."""
        load = TruckLoad.objects.create(
            year=2025, load_number=4, pickup_date=date.today()
        )
        
        shed = self.make_shed(
            serial="LOAD004A",
            customer_code=None,
            status=Shed.Status.ORDERED,
            load=load,
        )

        self.post_receive_load(load.id)

        shed.refresh_from_db()
        self.assertEqual(shed.status, Shed.Status.SOLD)

    def test_receive_load_with_no_sheds(self):
        """Test that receiving a load with no sheds still marks the load."""
        load = TruckLoad.objects.create(
            year=2025, load_number=5, pickup_date=date.today()
        )

        self.assertIsNone(load.received_date)

        resp = self.post_receive_load(load.id)
        self.assertIn(resp.status_code, (301, 302))

        load.refresh_from_db()
        self.assertIsNotNone(load.received_date)
