"""
Helper functions for store-aware lookups.

These are thin utilities to resolve a user's accessible stores and default
store without scattering group-parsing logic across the codebase.
"""
from __future__ import annotations

from django.contrib.auth.models import User

from .models import Store


def get_user_stores(user: User) -> "QuerySet[Store]":  # noqa: F821
    """
    Return the queryset of active stores associated with *user*.

    Association is determined by Django group membership: one group per store,
    using the naming convention "Store: <store name>".  For example, a user in
    the group "Store: Marietta" gains access to the Marietta store.
    """
    group_names = list(user.groups.values_list("name", flat=True))
    store_names = [
        name.replace("Store: ", "", 1)
        for name in group_names
        if name.startswith("Store: ")
    ]
    return Store.objects.filter(name__in=store_names, active=True)


MANAGEMENT_GROUP = "Management"


def is_management(user: User) -> bool:
    """
    Return ``True`` if *user* is a member of the ``"Management"`` Django group.

    Returns ``False`` for anonymous/unauthenticated users (those without a
    ``groups`` relation) as well as authenticated users who are not in the
    group.
    """
    if not hasattr(user, "groups"):
        return False
    return user.groups.filter(name=MANAGEMENT_GROUP).exists()


def get_default_store(user: User) -> Store | None:
    """
    Return the user's default store, or ``None`` if not set.

    Reads ``user.userprofile.default_store``.  Returns ``None`` gracefully if
    the profile does not exist or no default is configured.
    """
    profile = getattr(user, "userprofile", None)
    return getattr(profile, "default_store", None)
