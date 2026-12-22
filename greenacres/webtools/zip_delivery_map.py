"""Management editor for existing ZIP delivery assignments."""

from functools import cache

from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods
from pos import zcta
from pos.models import DeliveryPriceGroup, ZipDeliveryRate
from stores.decorators import management_required

SALT = "zip-delivery-map-v1"


@cache
def postal_places():
    # Load only in workers that serve the map. Keep the ZIP string intact.
    import zipcodes

    return {
        entry["zip_code"]: f"{entry['city']}, {entry['state']}"
        for entry in zipcodes.list_all()
        if entry.get("city") and entry.get("state")
    }


@management_required
@require_GET
def zip_detail(request, pk):
    rate = get_object_or_404(
        ZipDeliveryRate.objects.select_related(
            "delivery_price_group", "site_prep_price_group"
        ),
        pk=pk,
    )
    return render(
        request,
        "webtools/delivery_detail.html",
        {
            "title": f"Delivery ZIP {rate.zip_code}",
            "rate": rate,
            "place": postal_places().get(rate.zip_code),
            "group": rate.delivery_price_group,
            "groups": DeliveryPriceGroup.objects.order_by("name"),
        },
    )


@management_required
@require_GET
def group_detail(request, pk):
    group = get_object_or_404(DeliveryPriceGroup, pk=pk)
    return render(
        request,
        "webtools/delivery_detail.html",
        {
            "title": f"Delivery group · {group.name}",
            "group": group,
            "prices": [
                (label, getattr(group, field)) for label, field in group.price_fields()
            ],
            "members": group.zip_delivery_rates.order_by("zip_code"),
        },
    )


@management_required
@require_http_methods(["GET", "POST"])
def editor(request):
    error, preview, token = "", [], ""
    selected = request.POST.getlist("zips")
    group_id = request.POST.get("group", "")
    groups = DeliveryPriceGroup.objects.order_by("name")
    try:
        if request.method == "POST":
            action = request.POST.get("action")
            if action == "save":
                payload = signing.loads(
                    request.POST.get("token", ""), salt=SALT, max_age=1800
                )
                if payload["user"] != request.user.pk:
                    raise ValueError("This preview belongs to another user.")
                with transaction.atomic():
                    group = DeliveryPriceGroup.objects.get(pk=payload["group"])
                    for zip_code, old_group in payload["rows"]:
                        changed = ZipDeliveryRate.objects.filter(
                            zip_code=zip_code, delivery_price_group_id=old_group
                        ).update(delivery_price_group=group)
                        if changed != 1:
                            raise ValueError(
                                "Assignments changed since preview. Review the batch again."
                            )
                messages.success(
                    request, f"Saved {len(payload['rows'])} ZIP delivery assignments."
                )
                return redirect("webtools_zip_delivery_map")
            if action != "preview":
                raise ValueError("Choose Preview before saving.")
            if (
                not selected
                or len(selected) != len(set(selected))
                or len(selected) > 500
            ):
                raise ValueError("Select between 1 and 500 distinct ZIPs.")
            group = groups.get(pk=group_id)
            rows = list(
                ZipDeliveryRate.objects.filter(zip_code__in=selected).select_related(
                    "delivery_price_group"
                )
            )
            if len(rows) != len(selected):
                raise ValueError("One or more selected ZIPs no longer exist.")
            preview = [
                {
                    "zip": row.zip_code,
                    "old": row.delivery_price_group.name,
                    "new": group.name,
                }
                for row in rows
            ]
            token = signing.dumps(
                {
                    "user": request.user.pk,
                    "group": group.pk,
                    "rows": [
                        (row.zip_code, row.delivery_price_group_id) for row in rows
                    ],
                },
                salt=SALT,
            )
    except (ValueError, signing.BadSignature, DeliveryPriceGroup.DoesNotExist) as exc:
        error = (
            str(exc)
            if isinstance(exc, ValueError)
            else "The preview expired or is invalid. Preview again."
        )
    rows = list(
        ZipDeliveryRate.objects.select_related("delivery_price_group").order_by(
            "zip_code"
        )
    )
    return render(
        request,
        "webtools/zip_delivery_map.html",
        {
            "title": "ZIP Delivery Groups",
            "rows": rows,
            "groups": groups,
            "map_rows": [
                {
                    "zip": r.zip_code,
                    "group": r.delivery_price_group_id,
                    "place": postal_places().get(r.zip_code),
                    "url": reverse("delivery_zip_detail", args=[r.pk]),
                }
                for r in rows
            ],
            "map_groups": [
                {
                    "id": g.pk,
                    "name": g.name,
                    "url": reverse("delivery_group_detail", args=[g.pk]),
                }
                for g in groups
            ],
            "selected": selected,
            "selected_group": group_id,
            "preview": preview,
            "token": token,
            "error": error,
        },
        status=400 if error else 200,
    )


@management_required
@require_GET
def boundaries(request):
    try:
        bounds = tuple(
            float(v) for v in request.GET.get("bbox", "-91,24,-75,40").split(",")
        )
        if len(bounds) != 4:
            raise ValueError("Viewport needs four coordinates.")
        metadata, rows = zcta.load()
        result = zcta.geojson(zcta.intersect(rows, bounds))
        for feature in result["features"]:
            props = feature["properties"]
            props["place"] = postal_places().get(props["zip"])
        result["metadata"] = metadata
        return JsonResponse(result)
    except zcta.BoundaryUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid viewport or boundary data."}, status=400)
