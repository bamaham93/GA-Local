"""Management editor for existing ZIP delivery assignments."""

import json
import math
from decimal import Decimal
from functools import cache

from django import forms
from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_GET, require_http_methods
from pos import zcta
from pos.models import DeliveryPriceGroup, ZipDeliveryRate
from stores.decorators import management_required

SALT = "zip-delivery-map-v2"


@cache
def postal_places():
    # Load only in workers that serve the map. Keep the ZIP string intact.
    import zipcodes

    return {
        entry["zip_code"]: f"{entry['city']}, {entry['state']}"
        for entry in zipcodes.list_all()
        if entry.get("city") and entry.get("state")
    }


FIELDS = dict((field, label) for label, field in DeliveryPriceGroup.price_fields())


class PriceForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field, label in FIELDS.items():
            self.fields[field] = forms.DecimalField(
                label=label,
                required=False,
                min_value=0,
                max_digits=8,
                decimal_places=2,
                widget=forms.NumberInput(
                    attrs={"class": "form-control", "placeholder": "—"}
                ),
            )

    def clean(self):
        values = super().clean()
        if not FIELDS.keys() <= self.data.keys():
            raise forms.ValidationError("Incomplete price list. Reload and try again.")
        return values


def matrix(group):
    return {field: getattr(group, field) for field in FIELDS}


def revision(group, rates):
    state = [
        group.pk,
        matrix(group),
        sorted(
            (r.pk, r.zip_code, r.delivery_price_group_id, r.delivery_overrides_cents)
            for r in rates
        ),
    ]
    return salted_hmac(
        "zip-rates", json.dumps(state, default=str, sort_keys=True)
    ).hexdigest()


def exceptions(rates, prices):
    return [
        {
            "key": f"{rate.pk}:{field}",
            "zip": rate.zip_code,
            "label": FIELDS[field],
            "custom": Decimal(cents).scaleb(-2),
            "shared": prices[field],
        }
        for rate in rates
        for field, cents in rate.delivery_overrides_cents.items()
    ]


def apply_choices(request, rates, prices):
    clear = json.loads(request.POST.get("clear", "[]"))
    if (
        not isinstance(clear, list)
        or not all(isinstance(k, str) for k in clear)
        or not set(clear) <= {item["key"] for item in exceptions(rates, prices)}
    ):
        raise ValueError("Invalid custom price selection.")
    clear = set(clear)
    for rate in rates:
        remaining = {
            k: v
            for k, v in rate.delivery_overrides_cents.items()
            if f"{rate.pk}:{k}" not in clear
        }
        if remaining != rate.delivery_overrides_cents:
            rate.delivery_overrides_cents = remaining
            rate.save(update_fields=["delivery_overrides_cents"])


@management_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def zip_detail(request, pk):
    rate = get_object_or_404(
        ZipDeliveryRate.objects.select_for_update().select_related(
            "delivery_price_group"
        ),
        pk=pk,
    )
    group = rate.delivery_price_group
    version = revision(group, [rate])
    form = PriceForm(
        request.POST if request.method == "POST" else None,
        initial={k: rate.delivery_price(k) for k in rate.delivery_overrides_cents},
    )
    if request.method == "POST" and form.is_valid():
        if request.POST.get("version") != version:
            return HttpResponseBadRequest(
                "Prices changed. Reload the ZIP before editing."
            )
        rate.delivery_overrides_cents = {
            k: int(v * 100) for k, v in form.cleaned_data.items() if v is not None
        }
        rate.save(update_fields=["delivery_overrides_cents"])
        messages.success(request, f"Updated delivery prices for {rate.zip_code}.")
        return redirect("delivery_zip_detail", pk=pk)
    return render(
        request,
        "webtools/delivery_detail.html",
        {
            "title": f"Delivery ZIP {rate.zip_code}",
            "rate": rate,
            "place": postal_places().get(rate.zip_code),
            "group": group,
            "groups": DeliveryPriceGroup.objects.order_by("name"),
            "version": version,
            "form": form,
            "prices": [
                (form[k], getattr(group, k), k in rate.delivery_overrides_cents)
                for k in FIELDS
            ],
        },
    )


@management_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def group_detail(request, pk):
    group = get_object_or_404(DeliveryPriceGroup.objects.select_for_update(), pk=pk)
    members = list(group.zip_delivery_rates.select_for_update().order_by("zip_code"))
    version = revision(group, members)
    form = PriceForm(
        request.POST if request.method == "POST" else None, initial=matrix(group)
    )
    review = False
    if request.method == "POST" and form.is_valid():
        if request.POST.get("version") != version:
            return HttpResponseBadRequest(
                "Group membership or prices changed. Reload before editing."
            )
        review = True
        if request.POST.get("action") == "save":
            try:
                signed = signing.loads(
                    request.POST.get("approval", ""),
                    salt="delivery-group-review",
                    max_age=1800,
                )
                if signed != [request.user.pk, version, str(form.cleaned_data)]:
                    raise ValueError
                apply_choices(request, members, form.cleaned_data)
            except (signing.BadSignature, ValueError):
                return HttpResponseBadRequest("Review the group prices again.")
            DeliveryPriceGroup.objects.filter(pk=pk).update(**form.cleaned_data)
            messages.success(request, f"Updated delivery prices for {group.name}.")
            return redirect("delivery_group_detail", pk=pk)
    return render(
        request,
        "webtools/delivery_detail.html",
        {
            "title": f"Delivery group · {group.name}",
            "group": group,
            "members": members,
            "version": version,
            "form": form,
            "prices": [(form[k], getattr(group, k), False) for k in FIELDS],
            "review": review,
            "exceptions": exceptions(members, form.cleaned_data) if review else [],
            "approval": (
                signing.dumps(
                    [request.user.pk, version, str(form.cleaned_data)],
                    salt="delivery-group-review",
                )
                if review
                else ""
            ),
        },
    )


@management_required
@require_http_methods(["GET", "POST"])
def editor(request):
    error, preview, token = "", [], ""
    custom = []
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
                    group = DeliveryPriceGroup.objects.select_for_update().get(
                        pk=payload["group"]
                    )
                    locked = list(
                        ZipDeliveryRate.objects.select_for_update().filter(
                            zip_code__in=[code for code, _ in payload["rows"]]
                        )
                    )
                    if revision(group, locked) != payload["version"]:
                        raise ValueError(
                            "Assignments or prices changed since preview. Review again."
                        )
                    apply_choices(request, locked, matrix(group))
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
            custom = exceptions(rows, matrix(group))
            token = signing.dumps(
                {
                    "user": request.user.pk,
                    "version": revision(group, rows),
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
                    "custom": bool(r.delivery_overrides_cents),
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
            "exceptions": custom,
            "token": token,
            "error": error,
        },
        status=400 if error else 200,
    )


@gzip_page
@management_required
@require_GET
def boundaries(request):
    try:
        bounds = tuple(
            float(v) for v in request.GET.get("bbox", "-91,24,-75,40").split(",")
        )
        if len(bounds) != 4:
            raise ValueError("Viewport needs four coordinates.")
        places = postal_places()
        return HttpResponse(
            zcta.viewport_json(
                bounds,
                request.GET.get("detail", "fine"),
                lambda code: {"zip": code, "place": places.get(code)},
            ),
            content_type="application/json",
        )
    except zcta.BoundaryUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid viewport or boundary data."}, status=400)


@management_required
@require_http_methods(["POST"])
def lasso(request):
    """Evaluate full regional shapes, including parts outside the viewport."""
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
        points = data.get("points")
        mode = data.get("mode", "contained")
        if (
            mode not in ("contained", "greedy")
            or not isinstance(points, list)
            or not 3 <= len(points) <= 1500
        ):
            raise ValueError
        for point in points:
            if (
                not isinstance(point, list)
                or len(point) != 2
                or not all(type(v) in (int, float) and math.isfinite(v) for v in point)
                or not (-180 <= point[0] <= 180 and -90 <= point[1] <= 90)
            ):
                raise ValueError
        if points[0] == points[-1]:
            points.pop()
        if len(points) < 3:
            raise ValueError
        region = zcta.geometry(
            {"type": "Polygon", "coordinates": [points + [points[0]]]}
        )
        _, shapes = zcta.load()
        matches = region.intersects if mode == "greedy" else region.covers
        codes = ZipDeliveryRate.objects.values_list("zip_code", flat=True)
        return JsonResponse(
            {
                "zips": [
                    code for code in codes if code in shapes and matches(shapes[code])
                ]
            }
        )
    except zcta.BoundaryUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    except (ValueError, OverflowError, RecursionError):
        return JsonResponse(
            {"error": "Draw one closed area without crossing the line."}, status=400
        )
