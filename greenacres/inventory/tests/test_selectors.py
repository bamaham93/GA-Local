"""Tests for inventory/selectors.py store-scoped query helpers."""
from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import UserProfile
from inventory.models import ExtraLoadItem, ShadeStructure, Shed
from inventory.selectors import (
    get_extra_load_items_for_store,
    get_extra_load_items_for_user,
    get_shade_structures_for_store,
    get_shade_structures_for_user,
    get_sheds_for_store,
    get_sheds_for_user,
)
from stores.models import Store


def _make_shed(store=None, **kwargs):
    defaults = dict(
        serial="",
        width="10",
        length="16",
        style="M",
        siding_color="Whi",
        trim_color="Black",
        roofing_color="DBla",
        status="inv",
    )
    defaults.update(kwargs)
    return Shed.objects.create(store=store, **defaults)


def _make_shade(store=None, **kwargs):
    defaults = dict(
        width="14",
        length="14",
        structure_style="PAV",
        shape="OCT",
    )
    defaults.update(kwargs)
    return ShadeStructure.objects.create(store=store, **defaults)


def _make_extra(store=None, **kwargs):
    defaults = dict(name="Chair", width="2", length="3")
    defaults.update(kwargs)
    return ExtraLoadItem.objects.create(store=store, **defaults)


class GetShedsForStoreTest(TestCase):
    def setUp(self):
        self.store_a = Store.objects.create(name="Test-StoreA", code="test-store-a")
        self.store_b = Store.objects.create(name="Test-StoreB", code="test-store-b")
        self.shed_a = _make_shed(store=self.store_a)
        self.shed_b = _make_shed(store=self.store_b)

    def test_returns_only_sheds_for_requested_store(self):
        result = get_sheds_for_store(self.store_a)
        self.assertIn(self.shed_a, result)
        self.assertNotIn(self.shed_b, result)

    def test_empty_when_store_has_no_sheds(self):
        empty_store = Store.objects.create(name="Test-Empty", code="test-empty")
        self.assertEqual(get_sheds_for_store(empty_store).count(), 0)


class GetShadeStructuresForStoreTest(TestCase):
    def setUp(self):
        self.store_a = Store.objects.create(name="Test-StoreC", code="test-store-c")
        self.store_b = Store.objects.create(name="Test-StoreD", code="test-store-d")
        self.shade_a = _make_shade(store=self.store_a)
        self.shade_b = _make_shade(store=self.store_b)

    def test_returns_only_structures_for_requested_store(self):
        result = get_shade_structures_for_store(self.store_a)
        self.assertIn(self.shade_a, result)
        self.assertNotIn(self.shade_b, result)


class GetExtraLoadItemsForStoreTest(TestCase):
    def setUp(self):
        self.store_a = Store.objects.create(name="Test-StoreE", code="test-store-e")
        self.store_b = Store.objects.create(name="Test-StoreF", code="test-store-f")
        self.item_a = _make_extra(store=self.store_a)
        self.item_b = _make_extra(store=self.store_b)

    def test_returns_only_items_for_requested_store(self):
        result = get_extra_load_items_for_store(self.store_a)
        self.assertIn(self.item_a, result)
        self.assertNotIn(self.item_b, result)


class GetShedsForUserTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="worker", password="pw")
        self.store_a = Store.objects.create(name="Test-StoreG", code="test-store-g")
        self.store_b = Store.objects.create(name="Test-StoreH", code="test-store-h")
        self.shed_a = _make_shed(store=self.store_a)
        self.shed_b = _make_shed(store=self.store_b)

    def test_filters_by_default_store(self):
        UserProfile.objects.create(user=self.user, default_store=self.store_a)
        result = get_sheds_for_user(self.user)
        self.assertIn(self.shed_a, result)
        self.assertNotIn(self.shed_b, result)

    def test_returns_all_sheds_when_no_default_store(self):
        """No default store → safe fallback: return all sheds."""
        result = get_sheds_for_user(self.user)
        self.assertIn(self.shed_a, result)
        self.assertIn(self.shed_b, result)

    def test_returns_all_sheds_when_profile_default_is_null(self):
        UserProfile.objects.create(user=self.user, default_store=None)
        result = get_sheds_for_user(self.user)
        self.assertIn(self.shed_a, result)
        self.assertIn(self.shed_b, result)


class GetShadeStructuresForUserTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="worker2", password="pw")
        self.store_a = Store.objects.create(name="Test-StoreI", code="test-store-i")
        self.shade_a = _make_shade(store=self.store_a)
        self.shade_b = _make_shade(store=None)

    def test_filters_by_default_store(self):
        UserProfile.objects.create(user=self.user, default_store=self.store_a)
        result = get_shade_structures_for_user(self.user)
        self.assertIn(self.shade_a, result)
        self.assertNotIn(self.shade_b, result)

    def test_returns_all_when_no_default_store(self):
        result = get_shade_structures_for_user(self.user)
        self.assertIn(self.shade_a, result)
        self.assertIn(self.shade_b, result)


class GetExtraLoadItemsForUserTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="worker3", password="pw")
        self.store_a = Store.objects.create(name="Test-StoreJ", code="test-store-j")
        self.item_a = _make_extra(store=self.store_a)
        self.item_b = _make_extra(store=None)

    def test_filters_by_default_store(self):
        UserProfile.objects.create(user=self.user, default_store=self.store_a)
        result = get_extra_load_items_for_user(self.user)
        self.assertIn(self.item_a, result)
        self.assertNotIn(self.item_b, result)

    def test_returns_all_when_no_default_store(self):
        result = get_extra_load_items_for_user(self.user)
        self.assertIn(self.item_a, result)
        self.assertIn(self.item_b, result)
