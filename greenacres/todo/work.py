"""Store boundary shared by forms, dashboards, and future task producers."""

from django.contrib.auth import get_user_model
from stores.helpers import get_user_stores


def task_stores(user):
    # Staff/role flags alone never grant access to another store.
    from stores.models import Store

    if user.is_superuser:
        return Store.objects.filter(active=True)
    return get_user_stores(user)


def store_assignees(store):
    users = get_user_model().objects.filter(is_active=True).order_by("username")
    # Reuse the canonical helper, including legacy location group names.
    return users.filter(
        pk__in=[u.pk for u in users if task_stores(u).filter(pk=store.pk).exists()]
    )
