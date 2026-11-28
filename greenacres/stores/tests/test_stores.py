"""Tests for the stores app: Store model, UserProfile, and helper functions."""
from django.contrib.auth.models import AnonymousUser, Group, User
from django.test import RequestFactory, TestCase

from accounts.models import UserProfile
from stores.helpers import get_default_store, get_user_stores, is_admin, is_management
from stores.models import Store


class StoreModelTest(TestCase):
    def test_str(self):
        store = Store(name="Alpharetta", code="alpharetta")
        self.assertEqual(str(store), "Alpharetta")

    def test_active_default(self):
        store = Store.objects.create(name="Alpharetta", code="alpharetta")
        self.assertTrue(store.active)

    def test_stock_shed_target_default(self):
        store = Store.objects.create(name="Alpharetta", code="alpharetta")
        self.assertEqual(store.stock_shed_target, 0)

    def test_unique_name(self):
        Store.objects.create(name="Kennesaw", code="kennesaw")
        from django.db import IntegrityError

        with self.assertRaises(IntegrityError):
            Store.objects.create(name="Kennesaw", code="kennesaw2")

    def test_unique_code(self):
        Store.objects.create(name="Kennesaw", code="kennesaw")
        from django.db import IntegrityError

        with self.assertRaises(IntegrityError):
            Store.objects.create(name="Kennesaw2", code="kennesaw")

    def test_ordering_by_name(self):
        # Note: the data migration may have created a "Marietta" store already.
        # Use names that will sort consistently relative to each other.
        Store.objects.create(name="Test-Beta", code="test-beta")
        Store.objects.create(name="Test-Alpha", code="test-alpha")
        names = list(
            Store.objects.filter(name__startswith="Test-").values_list("name", flat=True)
        )
        self.assertEqual(names, ["Test-Alpha", "Test-Beta"])


class UserProfileTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pw")
        self.store = Store.objects.create(name="Alpharetta", code="alpharetta")

    def test_create_profile_with_default_store(self):
        profile = UserProfile.objects.create(user=self.user, default_store=self.store)
        self.assertEqual(profile.default_store, self.store)

    def test_create_profile_without_default_store(self):
        profile = UserProfile.objects.create(user=self.user)
        self.assertIsNone(profile.default_store)

    def test_store_set_null_on_store_delete(self):
        """UserProfile.default_store should become NULL when the store is deleted."""
        profile = UserProfile.objects.create(user=self.user, default_store=self.store)
        self.store.delete()
        profile.refresh_from_db()
        self.assertIsNone(profile.default_store)

    def test_profile_cascades_on_user_delete(self):
        UserProfile.objects.create(user=self.user, default_store=self.store)
        user_pk = self.user.pk
        self.user.delete()
        self.assertFalse(UserProfile.objects.filter(user_id=user_pk).exists())


class GetDefaultStoreTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="bob", password="pw")
        self.store = Store.objects.create(name="Alpharetta", code="alpharetta")

    def test_returns_default_store_when_set(self):
        UserProfile.objects.create(user=self.user, default_store=self.store)
        result = get_default_store(self.user)
        self.assertEqual(result, self.store)

    def test_returns_none_when_no_profile(self):
        result = get_default_store(self.user)
        self.assertIsNone(result)

    def test_returns_none_when_default_store_not_set(self):
        UserProfile.objects.create(user=self.user, default_store=None)
        result = get_default_store(self.user)
        self.assertIsNone(result)


class GetUserStoresTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="carol", password="pw")
        self.store_a = Store.objects.create(name="Test-Alpha", code="test-alpha")
        self.store_b = Store.objects.create(name="Test-Beta", code="test-beta")

    def _add_to_group(self, store_name):
        group, _ = Group.objects.get_or_create(name=f"Store: {store_name}")
        self.user.groups.add(group)

    def test_returns_stores_matching_group_membership(self):
        self._add_to_group("Test-Alpha")
        result = get_user_stores(self.user)
        self.assertIn(self.store_a, result)
        self.assertNotIn(self.store_b, result)

    def test_returns_store_matching_plain_group_name(self):
        group, _ = Group.objects.get_or_create(name="Test-Alpha")
        self.user.groups.add(group)
        result = get_user_stores(self.user)
        self.assertIn(self.store_a, result)
        self.assertNotIn(self.store_b, result)

    def test_returns_store_matching_plain_group_with_state_suffix(self):
        group, _ = Group.objects.get_or_create(name="Test-Alpha, GA")
        self.user.groups.add(group)
        result = get_user_stores(self.user)
        self.assertIn(self.store_a, result)
        self.assertNotIn(self.store_b, result)

    def test_returns_empty_when_no_store_groups(self):
        result = get_user_stores(self.user)
        self.assertFalse(
            result.filter(name__in=["Test-Alpha", "Test-Beta"]).exists()
        )

    def test_returns_multiple_stores(self):
        self._add_to_group("Test-Alpha")
        self._add_to_group("Test-Beta")
        result = get_user_stores(self.user)
        self.assertIn(self.store_a, result)
        self.assertIn(self.store_b, result)

    def test_ignores_inactive_stores(self):
        self.store_b.active = False
        self.store_b.save()
        self._add_to_group("Test-Beta")
        result = get_user_stores(self.user)
        self.assertNotIn(self.store_b, result)

    def test_ignores_non_store_groups(self):
        other_group, _ = Group.objects.get_or_create(name="Admin")
        self.user.groups.add(other_group)
        # Should find no stores for this user since they are only in "Admin"
        result = get_user_stores(self.user)
        self.assertFalse(
            result.filter(name__in=["Test-Alpha", "Test-Beta"]).exists()
        )


class IsManagementTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="dave", password="pw")
        self.mgmt_group, _ = Group.objects.get_or_create(name="Management")

    def test_returns_true_for_management_member(self):
        self.user.groups.add(self.mgmt_group)
        self.assertTrue(is_management(self.user))

    def test_returns_false_when_not_in_management(self):
        self.assertFalse(is_management(self.user))

    def test_returns_false_for_anonymous_user(self):
        self.assertFalse(is_management(AnonymousUser()))


class IsAdminTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="admin-member", password="pw")
        self.admin_group, _ = Group.objects.get_or_create(name="Admin")

    def test_returns_true_for_admin_member(self):
        self.user.groups.add(self.admin_group)
        self.assertTrue(is_admin(self.user))

    def test_returns_false_when_not_in_admin(self):
        self.assertFalse(is_admin(self.user))

    def test_returns_false_for_anonymous_user(self):
        self.assertFalse(is_admin(AnonymousUser()))


class UserRolesContextProcessorTest(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(username="eve", password="pw")
        self.mgmt_group, _ = Group.objects.get_or_create(name="Management")

    def _get_context(self, user):
        from greenacres.context_processors import user_roles

        request = self.factory.get("/")
        request.user = user
        return user_roles(request)

    def test_management_member_gets_true(self):
        self.user.groups.add(self.mgmt_group)
        ctx = self._get_context(self.user)
        self.assertTrue(ctx["is_management"])

    def test_non_management_member_gets_false(self):
        ctx = self._get_context(self.user)
        self.assertFalse(ctx["is_management"])

    def test_anonymous_user_gets_false(self):
        ctx = self._get_context(AnonymousUser())
        self.assertFalse(ctx["is_management"])
