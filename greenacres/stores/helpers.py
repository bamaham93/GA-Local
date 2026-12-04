"""
Helper functions for store-aware lookups.

These are thin utilities to resolve a user's accessible stores and default
store without scattering group-parsing logic across the codebase.
"""
from __future__ import annotations

from django.contrib.auth.models import User
from django.db.models import Q
from django.utils.text import slugify

from .models import Store


def _store_group_candidates(group_name: str) -> set[str]:
    """
    Return possible store identifiers represented by a Django group name.

    Newer setups use ``Store: <store name>``.  Some existing users are assigned
    to plain location groups such as ``Marietta, GA``; include the full value
    and the city/location portion before a comma so those users remain
    store-scoped without duplicating groups.
    """
    raw_name = group_name.removeprefix("Store: ").strip()
    candidates = {raw_name}
    if "," in raw_name:
        candidates.add(raw_name.split(",", 1)[0].strip())
    return {candidate for candidate in candidates if candidate}


def get_user_stores(user: User) -> "QuerySet[Store]":  # noqa: F821
    """
    Return the queryset of active stores associated with *user*.

    Association is determined by Django group membership. Preferred groups use
    the naming convention "Store: <store name>".  Existing plain location
    groups such as "Marietta, GA" are also accepted.
    """
    group_names = list(user.groups.values_list("name", flat=True))
    store_names = {
        candidate
        for group_name in group_names
        for candidate in _store_group_candidates(group_name)
    }
    store_codes = {slugify(name) for name in store_names}
    return Store.objects.filter(active=True).filter(
        Q(name__in=store_names) | Q(code__in=store_codes)
    )


MANAGEMENT_GROUP = "Management"
ADMIN_GROUP = "Admin"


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


def is_admin(user: User) -> bool:
    """Return True for members of the production "Admin" group."""
    if not hasattr(user, "groups"):
        return False
    return user.groups.filter(name=ADMIN_GROUP).exists()


def get_default_store(user: User) -> Store | None:
    """
    Return the user's default store, or ``None`` if not set.

    Reads ``user.userprofile.default_store``.  Returns ``None`` gracefully if
    the profile does not exist or no default is configured.
    """
    profile = getattr(user, "userprofile", None)
    return getattr(profile, "default_store", None)
