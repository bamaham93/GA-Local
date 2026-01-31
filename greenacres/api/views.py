"""
ViewSets for the GA-Local API.

These viewsets define the API endpoints and their behavior.
"""

from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response

from inventory.models import TruckLoad, Shed
from schedule.models import CalendarEvent
from leadtime.models import LeadTime
from todo.models import CashAudit
from webtools.models import SerialAlias

from .serializers import (
    TruckLoadSerializer,
    ShedSerializer,
    CalendarEventSerializer,
    LeadTimeSerializer,
    CashAuditSerializer,
    SerialAliasSerializer,
)


class TruckLoadViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing TruckLoad data.
    
    Provides list and detail views for truck loads.
    Read-only access for external applications.
    """

    queryset = TruckLoad.objects.all()
    serializer_class = TruckLoadSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    ordering = ["-year", "-load_number"]

    @action(detail=True, methods=["get"])
    def sheds(self, request, pk=None):
        """Get all sheds associated with this truck load."""
        truckload = self.get_object()
        sheds = truckload.shed_set.all()
        serializer = ShedSerializer(sheds, many=True)
        return Response(serializer.data)


class ShedViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Shed data.
    
    Provides list and detail views for sheds.
    Read-only access for external applications.
    """

    queryset = Shed.objects.all()
    serializer_class = ShedSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    filterset_fields = ["status", "width", "length", "style", "load"]
    search_fields = ["serial", "customer_code"]
    ordering_fields = ["order_date", "pickup_date", "serial"]
    ordering = ["-order_date"]


class CalendarEventViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Calendar Events.
    
    Provides list and detail views for scheduled events.
    Read-only access for external applications.
    """

    queryset = CalendarEvent.objects.all()
    serializer_class = CalendarEventSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    filterset_fields = ["kind", "status", "all_day", "truckload"]
    search_fields = ["title", "notes"]
    ordering_fields = ["start_dt", "created_at"]
    ordering = ["-start_dt"]


class LeadTimeViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Lead Time data.
    
    Provides list and detail views for vendor lead times.
    Read-only access for external applications.
    """

    queryset = LeadTime.objects.all()
    serializer_class = LeadTimeSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    filterset_fields = ["vendor", "product_line", "leadtime_units"]
    search_fields = ["vendor", "product_line"]
    ordering_fields = ["vendor", "product_line"]
    ordering = ["vendor"]


class CashAuditViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Cash Audit data.
    
    Requires authentication due to sensitive financial data.
    Provides list and detail views for cash audits.
    """

    queryset = CashAudit.objects.all()
    serializer_class = CashAuditSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["user"]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]


class SerialAliasViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Serial Alias data.
    
    Maps photo-embedded serial numbers to actual serial numbers.
    Read-only access for external applications.
    """

    queryset = SerialAlias.objects.all()
    serializer_class = SerialAliasSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    search_fields = ["photo_serial", "actual_serial"]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]

