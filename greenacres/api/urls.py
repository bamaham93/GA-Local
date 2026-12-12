from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework.permissions import IsAuthenticated
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from .discovery_views import health_view
from .mcp_views import McpView
from .pwa_views import OfflineSnapshotView, OfflineSyncView
from .views import (
    CalendarEventViewSet,
    HistoricalInventoryItemViewSet,
    LeadTimeViewSet,
    SerialAliasViewSet,
    ShedFieldChoicesView,
    ShedOptionViewSet,
    ShedViewSet,
    TruckLoadViewSet,
)

# Create a router and register our viewsets
router = DefaultRouter()
router.register(r"truckloads", TruckLoadViewSet, basename="truckload")
router.register(r"sheds", ShedViewSet, basename="shed")
router.register(
    r"historical-inventory",
    HistoricalInventoryItemViewSet,
    basename="historicalinventory",
)
router.register(r"events", CalendarEventViewSet, basename="calendarevent")
router.register(r"leadtimes", LeadTimeViewSet, basename="leadtime")
router.register(r"serialaliases", SerialAliasViewSet, basename="serialalias")
router.register(r"shedoptions", ShedOptionViewSet, basename="shedoption")

# The API URLs are determined automatically by the router
urlpatterns = [
    path("", include(router.urls)),
    path(
        "schema/",
        SpectacularAPIView.as_view(permission_classes=[IsAuthenticated]),
        name="api-schema",
    ),
    path(
        "docs/swagger/",
        SpectacularSwaggerView.as_view(
            url_name="api-schema", permission_classes=[IsAuthenticated]
        ),
        name="api-docs-swagger",
    ),
    path(
        "docs/redoc/",
        SpectacularRedocView.as_view(
            url_name="api-schema", permission_classes=[IsAuthenticated]
        ),
        name="api-docs-redoc",
    ),
    path("shed-field-choices/", ShedFieldChoicesView.as_view(), name="shed-field-choices"),
    path("auth/token/", obtain_auth_token, name="api-token-auth"),
    path("health/", health_view, name="crosscut-health"),
    path("mcp/", McpView.as_view(), name="mcp"),
    path("offline/sync/", OfflineSyncView.as_view(), name="offline-sync"),
    path(
        "offline/snapshot/",
        OfflineSnapshotView.as_view(),
        name="offline-snapshot",
    ),
]
