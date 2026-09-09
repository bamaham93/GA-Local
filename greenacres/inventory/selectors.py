"""
Store-scoped selector helpers for inventory list views.

These functions centralize the query logic needed to retrieve inventory
objects filtered by store, keeping view code free of raw ORM filter calls.

Usage example::

    from inventory.selectors import (
        get_sheds_for_store,
        get_sheds_for_user,
    )

    sheds = get_sheds_for_user(request.user)
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from django.contrib.auth.models import User
from django.db.models import OuterRef, QuerySet, Subquery

if TYPE_CHECKING:
    from stores.models import Store

from .models import ExtraLoadItem, ShadeStructure, Shed, ShedStatusLog


# ---------------------------------------------------------------------------
# Store-argument selectors
# ---------------------------------------------------------------------------


def get_sheds_for_store(store: "Store") -> QuerySet:
    """Return all Shed objects belonging to *store*."""
    return Shed.objects.filter(store=store)


def get_shade_structures_for_store(store: "Store") -> QuerySet:
    """Return all ShadeStructure objects belonging to *store*."""
    return ShadeStructure.objects.filter(store=store)


def get_extra_load_items_for_store(store: "Store") -> QuerySet:
    """Return all ExtraLoadItem objects belonging to *store*."""
    return ExtraLoadItem.objects.filter(store=store)


# ---------------------------------------------------------------------------
# User-argument selectors (resolve default store internally)
# ---------------------------------------------------------------------------


def get_sheds_for_user(user: User) -> QuerySet:
    """
    Return sheds filtered by *user*'s default store.

    Falls back to all sheds when the user has no default store configured
    (safe fallback for single-store deployments and super-users).
    """
    from stores.helpers import get_default_store

    store = get_default_store(user)
    if store is None:
        return Shed.objects.all()
    return get_sheds_for_store(store)


def get_shade_structures_for_user(user: User) -> QuerySet:
    """
    Return shade structures filtered by *user*'s default store.

    Falls back to all shade structures when no default store is set.
    """
    from stores.helpers import get_default_store

    store = get_default_store(user)
    if store is None:
        return ShadeStructure.objects.all()
    return get_shade_structures_for_store(store)


def get_extra_load_items_for_user(user: User) -> QuerySet:
    """
    Return extra load items filtered by *user*'s default store.

    Falls back to all extra load items when no default store is set.
    """
    from stores.helpers import get_default_store

    store = get_default_store(user)
    if store is None:
        return ExtraLoadItem.objects.all()
    return get_extra_load_items_for_store(store)


def annotate_sold_status_changed_at(sheds: QuerySet) -> QuerySet:
    """Annotate each shed with the latest audit timestamp for entering Sold."""
    sold_status_log = (
        ShedStatusLog.objects.filter(shed=OuterRef("pk"), new_status=Shed.Status.SOLD)
        .order_by("-timestamp")
        .values("timestamp")
    )
    return sheds.annotate(
        sold_status_changed_at=Subquery(sold_status_log[:1]),
    )
