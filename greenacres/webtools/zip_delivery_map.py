"""Staff editor for existing ZIP delivery assignments."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods
from pos import zcta
from pos.models import DeliveryPriceGroup, ZipDeliveryRate

SALT = "zip-delivery-map-v1"


def staff_required(view):
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


@login_required
@permission_required("pos.change_zipdeliveryrate", raise_exception=True)
@staff_required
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
                {"zip": r.zip_code, "group": r.delivery_price_group_id} for r in rows
            ],
            "map_groups": [{"id": g.pk, "name": g.name} for g in groups],
            "selected": selected,
            "selected_group": group_id,
            "preview": preview,
            "token": token,
            "error": error,
        },
        status=400 if error else 200,
    )


@login_required
@permission_required("pos.change_zipdeliveryrate", raise_exception=True)
@staff_required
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
        result["metadata"] = metadata
        return JsonResponse(result)
    except zcta.BoundaryUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid viewport or boundary data."}, status=400)
