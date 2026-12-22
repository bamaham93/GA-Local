"""
Reference data for the offline viewer: lead times, vendor links, and the
delivery & shed calculator (issue #491).

Unlike loads and inventory this data is not store-specific, and the online
pages show it to every signed-in user, so it is included in every snapshot.
The one exception mirrors the server: vendor links flagged ``management_only``
go only to users in the Management group.

The two calculators compute on the server today.  Offline the phone cannot ask
the server, so this module sends what the calculation needs:

* **Delivery & shed calculator.**  Delivery prices are looked up, not computed.
  Site-prep pricing is ``ceil_to_$10(local_price + zip_surcharge)``, where
  ``local_price`` depends only on the prep type and the shed dimensions.  The
  server computes ``local_price`` for every dimension combination here, using
  the same ``calculate_site_prep_price`` the online page uses, so the phone
  only adds the ZIP surcharge and rounds up.  The pricing rules therefore stay
  in one place (Python) and cannot drift.  Money is sent as integer cents.
* **Lead-time calculator.**  The result depends on a start date the user
  picks, so it cannot be precomputed.  The phone gets the raw schedule and
  lead-time data and a JavaScript port of ``pos.lead_time_calculator``;
  parity with the Python version is enforced by shared test vectors.

Nothing here writes to the database.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth.models import User
from django.db.models import Q

from inventory.models import Shed
from leadtime.models import Manufacturer
from pos.models import (
    DeliveryGroupSitePrepSurcharge,
    DeliveryPriceGroup,
    SitePrepType,
    ZipDeliveryRate,
    ZipSitePrepSurcharge,
)
from pos.site_prep_pricing import calculate_site_prep_price
from pos.views import (CATEGORY_DEFINITIONS, DELIVERY_RATE_METADATA,
                       FIXED_COST_ITEMS)
from reference.models import VendorLink
from stores.helpers import is_management


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _cents(value) -> int:
    """Exact integer cents for a Decimal that has at most two decimal places."""
    return int((Decimal(value) * 100).to_integral_value())


def _cents_or_none(value) -> int | None:
    return None if value is None else _cents(value)


def build_lead_times() -> dict:
    manufacturers = (
        Manufacturer.objects.filter(active=True)
        .prefetch_related("lead_times")
        .order_by("name")
    )
    result = []
    for manufacturer in manufacturers:
        lead_times = sorted(
            manufacturer.lead_times.all(), key=lambda item: item.product_line
        )
        result.append(
            {
                "id": manufacturer.pk,
                "name": manufacturer.name,
                "code": manufacturer.code,
                "category": manufacturer.category,
                "description": manufacturer.description,
                "shipping_days": manufacturer.shipping_days,
                "next_order_date": _iso(manufacturer.next_order_date),
                "order_interval_amount": manufacturer.order_interval_amount,
                "order_interval_unit": manufacturer.order_interval_unit or "",
                "lead_times": [
                    {
                        "id": item.pk,
                        "product_line": item.product_line,
                        "value": item.lead_time,
                        "units": item.leadtime_units,
                        "units_label": item.get_leadtime_units_display(),
                    }
                    for item in lead_times
                ],
            }
        )
    return {
        "categories": [
            {"slug": slug, "name": name} for slug, name in CATEGORY_DEFINITIONS
        ],
        "manufacturers": result,
    }


def build_vendor_links(user: User) -> list[dict]:
    links = VendorLink.objects.filter(
        Q(manufacturer__isnull=True) | Q(manufacturer__active=True)
    )
    if not is_management(user):
        links = links.filter(management_only=False)
    return [
        {
            "id": link.pk,
            "name": link.name,
            "url": link.url,
            "image_url": link.image_url,
            "description": link.description,
            "manufacturer_id": link.manufacturer_id,
        }
        for link in links.order_by("order", "name")
    ]


def _site_prep_grid(types: list[SitePrepType]) -> dict:
    """``local_price`` (cents) for every prep type and width x length."""
    widths = [value for value, _ in Shed.Width.choices]
    lengths = [value for value, _ in Shed.Length.choices]
    grid: dict[str, dict[str, int]] = {}
    for prep_type in types:
        sizes = {}
        for width in widths:
            for length in lengths:
                pricing = calculate_site_prep_price(prep_type, width, length)
                sizes[f"{width}x{length}"] = _cents(pricing["local_price"])
        grid[str(prep_type.pk)] = sizes
    return {"widths": widths, "lengths": lengths, "local_price_cents": grid}


def build_delivery() -> dict:
    columns = [
        {
            "field": field,
            "label": DELIVERY_RATE_METADATA.get(field, {}).get("label", label),
            "tooltip": DELIVERY_RATE_METADATA.get(field, {}).get("tooltip", ""),
        }
        for label, field in DeliveryPriceGroup.price_fields()
    ]
    fields = [column["field"] for column in columns]

    groups = {
        str(group.pk): {
            "name": group.name,
            "prices_cents": {
                field: _cents_or_none(getattr(group, field)) for field in fields
            },
        }
        for group in DeliveryPriceGroup.objects.all()
    }

    prep_types = list(SitePrepType.objects.filter(active=True).order_by("name"))
    active_type_ids = {prep_type.pk for prep_type in prep_types}

    zip_rates = list(
        ZipDeliveryRate.objects.select_related("site_prep_price_group").all()
    )
    zips = {
        rate.zip_code: {"group": rate.delivery_price_group_id, "surcharges_cents": {}}
        for rate in zip_rates
    }
    # Existing offline clients look up prices by integer group ID. Give
    # custom matrices snapshot-only IDs outside the persisted positive IDs.
    for rate in zip_rates:
        if rate.delivery_overrides_cents:
            base = groups[str(rate.delivery_price_group_id)]
            groups[str(-rate.pk)] = {
                "name": base["name"],
                "prices_cents": {**base["prices_cents"], **rate.delivery_overrides_cents},
            }
            zips[rate.zip_code]["group"] = -rate.pk
    # Resolve pricing with the same precedence as the online calculator:
    # an active ZIP override wins; otherwise use the ZIP's site-prep zone.
    zone_surcharges = {
        (group_id, type_id): surcharge
        for group_id, type_id, surcharge in (
            DeliveryGroupSitePrepSurcharge.objects.filter(
                site_prep_type_id__in=active_type_ids
            ).values_list("delivery_price_group_id", "site_prep_type_id", "surcharge")
        )
    }
    zip_overrides = {
        (rate_id, type_id): surcharge
        for rate_id, type_id, surcharge in (
            ZipSitePrepSurcharge.objects.filter(
                is_override=True, site_prep_type_id__in=active_type_ids
            ).values_list("zip_delivery_rate_id", "site_prep_type_id", "surcharge")
        )
    }
    for rate in zip_rates:
        for type_id in active_type_ids:
            surcharge = zip_overrides.get((rate.pk, type_id))
            if surcharge is None:
                surcharge = zone_surcharges.get(
                    (rate.site_prep_price_group_id, type_id)
                )
            if surcharge is not None:
                zips[rate.zip_code]["surcharges_cents"][str(type_id)] = _cents(
                    surcharge
                )

    return {
        "price_columns": columns,
        "fixed_cost_items": FIXED_COST_ITEMS,
        "groups": groups,
        "zips": zips,
        "site_prep_types": [
            {"id": prep_type.pk, "code": prep_type.code, "name": prep_type.name}
            for prep_type in prep_types
        ],
        "site_prep": _site_prep_grid(prep_types),
        # ceil_to_$10(local_price + surcharge), in cents.  Mirrors
        # pos.site_prep_pricing.calculate_site_prep_price.
        "site_prep_rounding_cents": 1000,
    }


def build_reference(user: User) -> dict:
    return {
        "lead_times": build_lead_times(),
        "vendor_links": build_vendor_links(user),
        "delivery": build_delivery(),
    }


