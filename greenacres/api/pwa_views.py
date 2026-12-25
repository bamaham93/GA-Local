"""
PWA views: web app manifest, service worker, and offline sync endpoint.

Serving manifest and SW as Django views (rather than raw static files) is
required so that:
- The manifest uses {% static %} to resolve hashed icon URLs correctly under
  WhiteNoise CompressedManifestStaticFilesStorage.
- The service worker is served from the root path (/sw.js) so its default
  scope covers the whole site, and receives the Service-Worker-Allowed: /
  response header required for that scope when the file is not at the root.
"""

from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from inventory.models import Shed, TruckLoad
from leadtime.models import LeadTime
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from schedule.models import CalendarEvent
from webtools.models import SerialAlias

from .offline_snapshot import build_snapshot
from .serializers import (
    CalendarEventSerializer,
    LeadTimeSerializer,
    OfflineSyncResponseSerializer,
    SerialAliasSerializer,
    ShedSerializer,
    TruckLoadSerializer,
)

# Third-party files the offline app shell needs, as linked by base.html.
PRECACHED_LIBRARIES = [
    "vendor/bootstrap-5.3.3/bootstrap.min.css",
    "vendor/bootstrap-5.3.3/bootstrap.bundle.min.js",
    "vendor/htmx-1.9.12/htmx.min.js",
    "vendor/sortable-4.1.7/sortable.min.css",
]


def manifest_view(request):
    """
    Return the PWA web app manifest as JSON with correctly hashed icon URLs.

    Using a Django view instead of a static file ensures that WhiteNoise's
    content-hashed URLs (CompressedManifestStaticFilesStorage) are reflected
    in the icon ``src`` values, which prevents 404s after a deployment that
    rotates static file hashes.
    """
    data = {
        "name": "CrossCut Management",
        "short_name": "CrossCut",
        "description": "Green Acres Management System",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#F5F5F0",
        "theme_color": "#4B8B3B",
        "icons": [
            {
                "src": static("icons/icon-192x192.png"),
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable",
            },
            {
                "src": static("icons/icon-512x512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable",
            },
        ],
    }
    return JsonResponse(data, content_type="application/manifest+json")


def service_worker_view(request):
    """
    Serve the service worker from the root path with the required headers.

    ``Service-Worker-Allowed: /`` grants the SW full-site scope even though
    the file is registered at ``/sw.js``.
    ``Cache-Control: no-store`` prevents the browser from caching the SW
    itself so updates are picked up promptly.

    Static asset URLs are resolved in Python and passed as context so the
    template doesn't need ``{% load static %}`` inside a JavaScript file
    (which can confuse the Django template parser when the tag syntax appears
    in comments).
    """
    asset_version = _static_asset_version()
    context = {
        "cache_version": asset_version,
        "css_url": f"{static('css/stylesheet.css')}?v={asset_version}",
        "vendor_urls": [static(path) for path in PRECACHED_LIBRARIES],
        "icon_192_url": static("icons/icon-192x192.png"),
        "icon_512_url": static("icons/icon-512x512.png"),
    }
    response = render(
        request, "pwa/sw.js", context, content_type="application/javascript"
    )
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-store"
    return response


def _static_asset_version() -> str:
    build_number = str(getattr(settings, "BUILD_NUMBER", "000000")).strip()
    if build_number.isdigit():
        build_number = build_number.zfill(6)
    if getattr(settings, "DEBUG", False):
        stylesheet_path = Path(settings.BASE_DIR) / "static" / "css" / "stylesheet.css"
        try:
            return str(int(stylesheet_path.stat().st_mtime))
        except OSError:
            pass
    return build_number


def _six_months_ago():
    return timezone.localdate() - timedelta(days=180)


class OfflineSyncResponseSerializer(serializers.Serializer):
    """Schema-only serializer describing the OfflineSyncView response payload."""

    generated_at = serializers.DateTimeField()
    sheds = ShedSerializer(many=True)
    truckloads = TruckLoadSerializer(many=True)
    leadtimes = LeadTimeSerializer(many=True)
    events = CalendarEventSerializer(many=True)
    serial_aliases = SerialAliasSerializer(many=True)


class OfflineSyncView(APIView):
    """
    Aggregated read-only snapshot for seeding the client-side offline cache.

    Returns sheds, truck loads, lead times, calendar events, and serial
    aliases in a single JSON response so the PWA client can populate
    IndexedDB (or a similar local store) in one request.

    Pagination is intentionally disabled — the client receives the full
    dataset.  The shed/truckload queries mirror ShedViewSet's default
    6-month window so the payload size stays bounded.

    Requires authentication (token or session).
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get offline sync snapshot",
        description=(
            "Returns an aggregated payload used by the PWA for offline cache "
            "priming. Includes sheds, truck loads, lead times, calendar events, "
            "and serial alias mappings."
        ),
        responses={200: OfflineSyncResponseSerializer},
    )
    def get(self, request):
        six_months_ago = _six_months_ago()

        sheds_qs = (
            Shed.objects.filter(
                Q(order_date__gte=six_months_ago)
                | Q(order_date__isnull=True, pickup_date__gte=six_months_ago)
                | Q(order_date__isnull=True, pickup_date__isnull=True)
                | Q(order_date__gt=timezone.localdate())
                | Q(pickup_date__gt=timezone.localdate())
            )
            .select_related("load")
            .prefetch_related("option_links__option")
        )

        truckloads_qs = TruckLoad.objects.filter(
            Q(pickup_date__gte=six_months_ago)
            | Q(pickup_date__isnull=True, year__gte=timezone.now().year)
            | Q(pickup_date__gt=timezone.localdate())
        )

        return Response(
            {
                "generated_at": timezone.now().isoformat(),
                "sheds": ShedSerializer(sheds_qs, many=True).data,
                "truckloads": TruckLoadSerializer(truckloads_qs, many=True).data,
                "leadtimes": LeadTimeSerializer(LeadTime.objects.all(), many=True).data,
                "events": CalendarEventSerializer(
                    CalendarEvent.objects.all(), many=True
                ).data,
                "serial_aliases": SerialAliasSerializer(
                    SerialAlias.objects.all(), many=True
                ).data,
            }
        )


class OfflineSnapshotView(APIView):
    """
    Read-only snapshot for the offline viewer (issue #491).

    Upcoming loads (pickup date set, not received) with their sheds, shed
    shipment parts, extra load items and shade structures, plus the sheds
    currently in inventory.  Scoped to the requesting user's store; see
    ``api.offline_snapshot`` for the contract and the scoping rules.

    GET only.  The payload holds customer codes, so it is marked ``no-store``
    to keep browsers and proxies from caching it; the viewer keeps its own copy
    in IndexedDB and replaces it wholesale on every refresh.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get offline viewer snapshot",
        description=(
            "Versioned, store-scoped, read-only snapshot of upcoming loads "
            "and current inventory for the offline viewer. Includes "
            "``schema_version`` and ``min_viewer_version`` so an older viewer "
            "can refuse a shape it does not understand."
        ),
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        response = Response(build_snapshot(request.user))
        response["Cache-Control"] = "no-store"
        return response
