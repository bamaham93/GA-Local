"""Tests for the notifications app."""
from django.test import TestCase
from django.contrib.auth.models import User
from django.urls import reverse
from notifications.models import Notification
from notifications.services import NotificationService
from inventory.models import Shed, TruckLoad


class NotificationModelTest(TestCase):
    """Test the Notification model."""
    
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
    
    def test_create_notification(self):
        """Test creating a basic notification."""
        notif = Notification.objects.create(
            message="Test notification",
            severity=Notification.Severity.WARNING,
            category="test",
            user=self.user,
        )
        self.assertEqual(notif.message, "Test notification")
        self.assertEqual(notif.severity, "warning")
        self.assertFalse(notif.dismissed)
        self.assertIsNotNone(notif.created_at)
    
    def test_notification_str(self):
        """Test notification string representation."""
        notif = Notification.objects.create(
            message="This is a test message",
            severity=Notification.Severity.INFO,
            category="test",
        )
        self.assertIn("INFO:", str(notif))
        self.assertIn("This is a test", str(notif))
    
    def test_dismiss_notification(self):
        """Test dismissing a notification."""
        notif = Notification.objects.create(
            message="Test",
            severity=Notification.Severity.INFO,
            category="test",
        )
        self.assertFalse(notif.dismissed)
        self.assertIsNone(notif.dismissed_at)
        
        notif.dismiss()
        
        self.assertTrue(notif.dismissed)
        self.assertIsNotNone(notif.dismissed_at)
    
    def test_notification_with_context(self):
        """Test notification linked to a model instance."""
        load = TruckLoad.objects.create(year=2026, load_number=1)
        notif = Notification.objects.create(
            message="Load issue",
            severity=Notification.Severity.ERROR,
            category="load_validation",
            context_object=load,
        )
        self.assertEqual(notif.context_object, load)


class NotificationServiceTest(TestCase):
    """Test the NotificationService."""
    
    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="testpass")
    
    def test_create_notification(self):
        """Test creating notification via service."""
        notif = NotificationService.create(
            message="Service test",
            severity="warning",
            category="test",
            user=self.user,
        )
        self.assertIsInstance(notif, Notification)
        self.assertEqual(notif.message, "Service test")
        self.assertEqual(notif.severity, "warning")
        self.assertEqual(notif.user, self.user)
    
    def test_create_with_context(self):
        """Test creating notification with context object."""
        load = TruckLoad.objects.create(year=2026, load_number=1)
        notif = NotificationService.create(
            message="Load validation failed",
            severity="warning",
            category="load_validation",
            context_object=load,
        )
        self.assertEqual(notif.context_object, load)
    
    def test_get_active_notifications(self):
        """Test retrieving active notifications."""
        # Create some notifications
        NotificationService.create("Active 1", user=self.user)
        NotificationService.create("Active 2", user=self.user)
        notif3 = NotificationService.create("Dismissed", user=self.user)
        notif3.dismiss()
        
        active = NotificationService.get_active(user=self.user)
        self.assertEqual(active.count(), 2)
    
    def test_get_active_system_wide(self):
        """Test retrieving system-wide notifications."""
        NotificationService.create("User notif", user=self.user)
        NotificationService.create("System notif", user=None)
        
        # User should see both user-specific and system-wide
        user_active = NotificationService.get_active(user=self.user)
        self.assertEqual(user_active.count(), 2)
        
        # System-wide only
        system_active = NotificationService.get_active(user=None)
        self.assertEqual(system_active.count(), 1)
    
    def test_filter_by_category(self):
        """Test filtering notifications by category."""
        NotificationService.create("Load 1", category="load_validation", user=self.user)
        NotificationService.create("Load 2", category="load_validation", user=self.user)
        NotificationService.create("Inventory", category="inventory", user=self.user)
        
        load_notifs = NotificationService.get_active(user=self.user, category="load_validation")
        self.assertEqual(load_notifs.count(), 2)
    
    def test_filter_by_severity(self):
        """Test filtering notifications by severity."""
        NotificationService.create("Warning", severity="warning", user=self.user)
        NotificationService.create("Error", severity="error", user=self.user)
        NotificationService.create("Info", severity="info", user=self.user)
        
        warnings = NotificationService.get_active(user=self.user, severity="warning")
        self.assertEqual(warnings.count(), 1)
    
    def test_dismiss_by_id(self):
        """Test dismissing notification by ID."""
        notif = NotificationService.create("Test", user=self.user)
        
        result = NotificationService.dismiss(notif.id)
        self.assertTrue(result)
        
        notif.refresh_from_db()
        self.assertTrue(notif.dismissed)
    
    def test_dismiss_nonexistent(self):
        """Test dismissing non-existent notification."""
        result = NotificationService.dismiss(99999)
        self.assertFalse(result)
    
    def test_dismiss_all_for_user(self):
        """Test dismissing all notifications for a user."""
        NotificationService.create("Test 1", user=self.user)
        NotificationService.create("Test 2", user=self.user)
        NotificationService.create("Test 3", user=self.user)
        
        count = NotificationService.dismiss_all(user=self.user)
        self.assertEqual(count, 3)
        
        active = NotificationService.get_active(user=self.user)
        self.assertEqual(active.count(), 0)
    
    def test_dismiss_all_by_category(self):
        """Test dismissing all notifications in a category."""
        NotificationService.create("Load 1", category="load_validation", user=self.user)
        NotificationService.create("Load 2", category="load_validation", user=self.user)
        NotificationService.create("Inventory", category="inventory", user=self.user)
        
        count = NotificationService.dismiss_all(user=self.user, category="load_validation")
        self.assertEqual(count, 2)
        
        active = NotificationService.get_active(user=self.user)
        self.assertEqual(active.count(), 1)  # Only inventory left
    
    def test_get_count(self):
        """Test getting notification count."""
        NotificationService.create("Test 1", user=self.user)
        NotificationService.create("Test 2", user=self.user)
        
        count = NotificationService.get_count(user=self.user)
        self.assertEqual(count, 2)



class NotificationViewsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewuser", password="testpass")
        self.client.force_login(self.user)

    def test_load_validation_notification_includes_review_link(self):
        load = TruckLoad.objects.create(year=2026, load_number=7)
        NotificationService.create(
            message="Load too long",
            severity="warning",
            category="load_validation",
            user=self.user,
            context_object=load,
        )

        resp = self.client.get(reverse("notifications:get_notifications"))
        self.assertEqual(resp.status_code, 200)

        data = resp.json()["notifications"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["action_url"], reverse("review_load", args=[load.id]))


    def test_load_validation_non_truckload_context_has_no_action_link(self):
        shed = Shed.objects.create(
            serial="LSCTX001",
            width="10",
            length="16",
            style="M",
            siding_painted=True,
            siding_color="Whi",
            trim_color="Black",
            roofing_color="DBla",
            status="ordd",
        )
        NotificationService.create(
            message="Mismatched context",
            severity="warning",
            category="load_validation",
            user=self.user,
            context_object=shed,
        )

        resp = self.client.get(reverse("notifications:get_notifications"))
        self.assertEqual(resp.status_code, 200)

        data = resp.json()["notifications"]
        self.assertEqual(len(data), 1)
        self.assertIsNone(data[0]["action_url"])

    def test_non_load_validation_notification_has_no_action_link(self):
        NotificationService.create(
            message="Inventory note",
            severity="info",
            category="inventory",
            user=self.user,
        )

        resp = self.client.get(reverse("notifications:get_notifications"))
        self.assertEqual(resp.status_code, 200)

        data = resp.json()["notifications"]
        self.assertEqual(len(data), 1)
        self.assertIsNone(data[0]["action_url"])
