"""
Navigation link definitions.

To add a new nav link, append an entry to ``NAV_LINKS``.  Each entry is a
plain dict with the following keys:

``label`` (str)
    Human-readable text displayed in the navbar.

``url_name`` (str)
    Django URL name used to generate the ``href``.  Must be resolvable by
    ``{% url url_name %}`` in a template.

``management_only`` (bool, optional)
    When ``True`` the link is only shown to members of the "Management"
    Django group and the underlying view must be protected with
    ``@management_required`` (or ``ManagementRequiredMixin``).
    Defaults to ``False``.

Example - adding a new management-only link::

    NAV_LINKS = [
        {
            "label": "Reports Dashboard",
            "url_name": "management:dashboard",
            "management_only": True,
        },
    ]

To protect the corresponding view use::

    from stores.decorators import management_required

    @management_required
    def reports_dashboard(request):
        ...
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser

# ---------------------------------------------------------------------------
# Link registry
# ---------------------------------------------------------------------------

NAV_LINKS: list[dict] = [
    {
        "label": "Management Dashboard",
        "url_name": "management:dashboard",
        "management_only": True,
    },
    {
        "label": "Revenue Dashboard",
        "url_name": "management:revenue_dashboard",
        "management_only": True,
    },
    {
        "label": "Cash Drawer Audits",
        "url_name": "management:cash_audit_list",
        "management_only": True,
    },
    {
        "label": "ZIP Delivery Groups",
        "url_name": "webtools_zip_delivery_map",
        "management_only": True,
    },
    {
        "label": "Site Prep ZIP Pricing",
        "url_name": "management:site_prep_pricing",
        "admin_or_management_only": True,
    },
    {
        "label": "Emails and People",
        "url_name": "notifications:emails",
        "admin_or_management_only": True,
    },
    {
        "label": "Time Card Hours",
        "url_name": "management:time_card_hours",
        "management_only": True,
    },
    {
        "label": "PO Shipping PDF Import",
        "url_name": "po_shipping_pdf_import",
        "management_only": True,
    },
]


def get_nav_links_for_user(user: "AbstractBaseUser") -> list[dict]:
    """
    Return the subset of :data:`NAV_LINKS` that *user* is allowed to see.

    Management-only links are filtered out unless *user* belongs to the
    "Management" Django group.
    """
    from stores.helpers import is_admin, is_management

    user_is_management = is_management(user)
    user_is_admin = is_admin(user)
    return [
        link
        for link in NAV_LINKS
        if (not link.get("management_only", False) or user_is_management)
        and (
            not link.get("admin_or_management_only", False)
            or user_is_admin
            or user_is_management
        )
    ]
