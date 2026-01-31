"""
URL configuration for the GA-Local API.

This module defines all API endpoints using Django REST Framework routers.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.authtoken.views import obtain_auth_token

from .views import (
    TruckLoadViewSet,
    ShedViewSet,
    CalendarEventViewSet,
    LeadTimeViewSet,
    CashAuditViewSet,
    SerialAliasViewSet,
)

# Create a router and register our viewsets
router = DefaultRouter()
router.register(r"truckloads", TruckLoadViewSet, basename="truckload")
router.register(r"sheds", ShedViewSet, basename="shed")
router.register(r"events", CalendarEventViewSet, basename="calendarevent")
router.register(r"leadtimes", LeadTimeViewSet, basename="leadtime")
router.register(r"cashaudits", CashAuditViewSet, basename="cashaudit")
router.register(r"serialaliases", SerialAliasViewSet, basename="serialalias")

# The API URLs are determined automatically by the router
urlpatterns = [
    path("", include(router.urls)),
    path("auth/token/", obtain_auth_token, name="api-token-auth"),
]
