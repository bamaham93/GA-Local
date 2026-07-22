"""
ViewSets for the GA-Local API.

These viewsets define the API endpoints and their behavior.
"""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from inventory.models import HistoricalInventoryItem, Shed, ShedOption, TruckLoad
from leadtime.models import LeadTime
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.renderers import JSONRenderer
from rest_framework.views import APIView
from rest_framework.response import Response
from schedule.models import CalendarEvent
from webtools.models import SerialAlias

from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view

from .serializers import (
    CalendarEventSerializer,
    HistoricalInventoryItemSerializer,
    LeadTimeSerializer,
    SerialAliasSerializer,
    ShedFieldChoicesResponseSerializer,
    ShedOptionCatalogSerializer,
    ShedSerializer,
    TruckLoadSerializer,
)


def get_six_months_ago():
    """Calculate the date 6 months ago from today."""
    return timezone.now().date() - timedelta(days=180)


INCLUDE_OLD_PARAMETER = OpenApiParameter(
    name="include_old",
    type=bool,
    location=OpenApiParameter.QUERY,
    description=(
        "Set to true to include all historical records. "
        "By default, endpoints return a rolling six-month window."
    ),
    required=False,
)


class TruckLoadViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing TruckLoad data.

    Provides list and detail views for truck loads.
    Read-only access for external applications.
    Only returns data from the last 6 months or future data by default.

    Query Parameters:
        include_old (bool): Set to 'true' to include all historical data.
                           Default is false (6-month filter applied).
    """

    serializer_class = TruckLoadSerializer
    permission_classes = [permissions.IsAuthenticated]
    ordering = ["-year", "-load_number"]

    def get_queryset(self):
        """
        Filter to only show truckloads from the last 6 months or with no pickup date yet.
        Can be disabled with ?include_old=true query parameter.
        """
        include_old = (
            self.request.query_params.get("include_old", "false").lower() == "true"
        )

        if include_old:
            # Return all truckloads without date filtering
            return TruckLoad.objects.all()

        # Apply 6-month filter
        six_months_ago = get_six_months_ago()
        return TruckLoad.objects.filter(
            Q(pickup_date__gte=six_months_ago)
            | Q(pickup_date__isnull=True, year__gte=timezone.now().year)
            | Q(pickup_date__gt=timezone.now().date())  # Future dates
        )

    @extend_schema(
        summary="List sheds in a truck load",
        description="Returns all shed records assigned to the selected truck load.",
        responses={200: ShedSerializer(many=True)},
    )
    @action(detail=True, methods=["get"])
    def sheds(self, request, pk=None):
        """Get all sheds associated with this truck load."""
        truckload = self.get_object()
        sheds = truckload.shed_set.all()
        serializer = ShedSerializer(sheds, many=True)
        return Response(serializer.data)


class ShedViewSet(viewsets.ModelViewSet):
    """
    API endpoint for viewing and creating Shed data.

    Provides list, detail, create, update, and delete views for sheds.
    Read-only access for unauthenticated users, write access for authenticated users.
    Only returns data from the last 6 months or future data by default.

    Query Parameters:
        include_old (bool): Set to 'true' to include all historical data.
                           Default is false (6-month filter applied).
    """

    serializer_class = ShedSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ["status", "width", "length", "style", "load"]
    search_fields = ["serial", "customer_code"]
    ordering_fields = ["order_date", "pickup_date", "serial"]
    ordering = ["-order_date"]

    def get_queryset(self):
        """
        Filter to only show sheds from the last 6 months or with no dates yet.
        Can be disabled with ?include_old=true query parameter.
        """
        include_old = (
            self.request.query_params.get("include_old", "false").lower() == "true"
        )

        if include_old:
            # Return all sheds without date filtering
            return Shed.objects.all()

        # Apply 6-month filter
        six_months_ago = get_six_months_ago()
        return Shed.objects.filter(
            Q(order_date__gte=six_months_ago)
            | Q(order_date__isnull=True, pickup_date__gte=six_months_ago)
            | Q(order_date__isnull=True, pickup_date__isnull=True)
            | Q(order_date__gt=timezone.now().date())  # Future order dates
            | Q(pickup_date__gt=timezone.now().date())  # Future pickup dates
        )

    @extend_schema(
        summary="Download sold sheds as JSON",
        description=(
            "Downloads sold sheds from the rolling six-month window. "
            "Set include_old=true to download all sold sheds."
        ),
        parameters=[INCLUDE_OLD_PARAMETER],
        responses={200: ShedSerializer(many=True)},
    )
    @action(
        detail=False,
        methods=["get"],
        url_path="sold-export",
        renderer_classes=[JSONRenderer],
    )
    def sold_export(self, request):
        """Return an unpaginated JSON attachment containing sold sheds."""
        sheds = (
            self.get_queryset()
            .filter(status=Shed.Status.SOLD)
            .select_related("load")
            .prefetch_related("option_links__option")
            .order_by("-order_date", "-pickup_date", "serial")
        )
        serializer = self.get_serializer(sheds, many=True)
        response = Response(serializer.data)
        scope = (
            "all"
            if request.query_params.get("include_old", "false").lower() == "true"
            else "last-six-months"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="sold-sheds-{scope}-'
            f'{timezone.now().date().isoformat()}.json"'
        )
        return response


class HistoricalInventoryItemViewSet(viewsets.ModelViewSet):
    """
    API endpoint for historical-only inventory reference data.

    These records preserve legacy inventory rows without creating live Shed,
    ShadeStructure, load-planning, checklist, or calendar workflow records.
    Serial numbers are unique within this historical table.
    """

    queryset = HistoricalInventoryItem.objects.all()
    serializer_class = HistoricalInventoryItemSerializer
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = [
        "vendor_code",
        "status",
        "product_category",
        "material",
        "date_purchased_from_vendor",
    ]
    search_fields = ["serial_number", "customer_code", "raw_description"]
    ordering_fields = [
        "serial_number",
        "date_purchased_from_vendor",
        "customer_code",
        "imported_at",
    ]
    ordering = ["serial_number"]


class CalendarEventViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Calendar Events.

    Provides list and detail views for scheduled events.
    Read-only access for external applications.
    """

    queryset = CalendarEvent.objects.all()
    serializer_class = CalendarEventSerializer
    permission_classes = [permissions.IsAuthenticated]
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
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = [
        "manufacturer",
        "manufacturer__code",
        "product_line",
        "leadtime_units",
    ]
    search_fields = ["manufacturer__name", "manufacturer__code", "product_line"]
    ordering_fields = ["manufacturer__name", "manufacturer__code", "product_line"]
    ordering = ["manufacturer__name", "product_line"]


class SerialAliasViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for viewing Serial Alias data.

    Maps photo-embedded serial numbers to actual serial numbers.
    Read-only access for external applications.
    """

    queryset = SerialAlias.objects.all()
    serializer_class = SerialAliasSerializer
    permission_classes = [permissions.IsAuthenticated]
    search_fields = ["photo_serial", "actual_serial"]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]


class ShedOptionViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for viewing ShedOption catalog entries."""

    queryset = ShedOption.objects.all()
    serializer_class = ShedOptionCatalogSerializer
    permission_classes = [permissions.IsAuthenticated]
    search_fields = ["name", "code", "default_note"]
    ordering_fields = ["name", "code"]
    ordering = ["name"]


class ShedFieldChoicesView(APIView):
    """API endpoint for viewing allowed choices for Shed basic fields."""

    permission_classes = [permissions.IsAuthenticated]
    choice_fields = [
        "width",
        "length",
        "style",
        "status",
        "siding_color",
        "trim_color",
        "shutter_color",
        "door_color",
        "roofing_color",
        "door_location",
    ]

    @extend_schema(responses=ShedFieldChoicesResponseSerializer)
    def get(self, request):
        fields = []
        for field_name in self.choice_fields:
            model_field = Shed._meta.get_field(field_name)
            field_choices = getattr(model_field, "choices", ()) or ()
            fields.append(
                {
                    "name": field_name,
                    "allow_blank": model_field.blank,
                    "allow_null": model_field.null,
                    "choices": [
                        {"value": value, "label": str(label)}
                        for value, label in field_choices
                    ],
                }
            )

        serializer = ShedFieldChoicesResponseSerializer({"fields": fields})
        return Response(serializer.data)


TruckLoadViewSet = extend_schema_view(
    list=extend_schema(
        summary="List truck loads",
        parameters=[INCLUDE_OLD_PARAMETER],
    ),
)(TruckLoadViewSet)

ShedViewSet = extend_schema_view(
    list=extend_schema(
        summary="List sheds",
        parameters=[INCLUDE_OLD_PARAMETER],
    ),
)(ShedViewSet)
