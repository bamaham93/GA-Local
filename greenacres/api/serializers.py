"""
Serializers for the GA-Local API.

These serializers define how model instances are converted to/from JSON
for the REST API endpoints.
"""

from django.contrib.auth.models import User
from django.db import transaction
from inventory.models import (
    HistoricalInventoryItem,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from leadtime.models import LeadTime
from rest_framework import serializers
from schedule.models import CalendarEvent
from webtools.models import SerialAlias


class UserSerializer(serializers.ModelSerializer):
    """Serializer for User model (minimal fields for security)."""

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name"]
        read_only_fields = ["id", "username"]


class TruckLoadSerializer(serializers.ModelSerializer):
    """Serializer for TruckLoad model."""

    shed_count = serializers.SerializerMethodField()

    class Meta:
        model = TruckLoad
        fields = [
            "id",
            "year",
            "load_number",
            "ordered",
            "order_date",
            "pickup_date",
            "received_date",
            "notes",
            "shed_count",
        ]
        read_only_fields = ["id", "shed_count"]

    def get_shed_count(self, obj) -> int:
        """Get the count of sheds in this truckload."""
        return obj.shed_set.count()


class ShedOptionSerializer(serializers.ModelSerializer):
    """Serializer for ShedOption model."""

    class Meta:
        model = ShedOption
        fields = ["id", "name", "code"]
        read_only_fields = ["id"]


class ShedOptionCatalogSerializer(serializers.ModelSerializer):
    """Serializer for ShedOption catalog list endpoint."""

    class Meta:
        model = ShedOption
        fields = [
            "id",
            "name",
            "code",
            "default_note",
            "is_locatable",
            "floorplan_width_ft",
            "floorplan_depth_ft",
        ]
        read_only_fields = ["id"]


class ShedOptionAssignmentSerializer(serializers.ModelSerializer):
    """Serializer for assigning options to sheds with quantity and notes."""

    option_id = serializers.PrimaryKeyRelatedField(
        queryset=ShedOption.objects.all(), source="option", write_only=True
    )
    option = ShedOptionSerializer(read_only=True)

    class Meta:
        model = ShedOptionAssignment
        fields = ["id", "option", "option_id", "quantity", "note"]
        read_only_fields = ["id"]


class ShedChoiceSerializer(serializers.Serializer):
    """Serializer for a single allowed choice value."""

    value = serializers.CharField()
    label = serializers.CharField()


class ShedFieldChoicesSerializer(serializers.Serializer):
    """Serializer for allowed choices of a Shed field."""

    name = serializers.CharField()
    allow_blank = serializers.BooleanField()
    allow_null = serializers.BooleanField()
    choices = ShedChoiceSerializer(many=True)


class ShedFieldChoicesResponseSerializer(serializers.Serializer):
    """Serializer for Shed field choices metadata response."""

    fields = ShedFieldChoicesSerializer(many=True)


class HistoricalInventoryItemSerializer(serializers.ModelSerializer):
    """Serializer for historical-only inventory reference records."""

    class Meta:
        model = HistoricalInventoryItem
        fields = [
            "id",
            "vendor_code",
            "serial_number",
            "raw_description",
            "date_purchased_from_vendor",
            "customer_code",
            "status",
            "product_category",
            "material",
            "width",
            "length",
            "parsed_attributes",
            "duplicate_key",
            "source_row_number",
            "source_name",
            "imported_at",
            "updated_at",
        ]
        read_only_fields = ["id", "imported_at", "updated_at"]

    def validate_serial_number(self, value):
        serial_number = value.strip().upper()
        queryset = HistoricalInventoryItem.objects.filter(
            serial_number__iexact=serial_number
        )
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "A historical inventory record with this serial number already exists."
            )
        return serial_number


class ShedSerializer(serializers.ModelSerializer):
    """Serializer for Shed model with nested options support."""

    load = TruckLoadSerializer(read_only=True)
    load_id = serializers.PrimaryKeyRelatedField(
        queryset=TruckLoad.objects.all(),
        source="load",
        write_only=True,
        required=False,
        allow_null=True,
    )

    # Add nested options field
    options = ShedOptionAssignmentSerializer(
        source="option_links", many=True, required=False
    )

    class Meta:
        model = Shed
        fields = [
            "id",
            "serial",
            "customer_code",
            "width",
            "length",
            "style",
            "NED",
            "status",
            "siding_painted",
            "lp_smart_siding",
            "siding_color",
            "trim_color",
            "window_grid_color",
            "shutter_color",
            "door_color",
            "roofing_color",
            "door_location",
            "load",
            "load_id",
            "notes",
            "order_date",
            "pickup_date",
            "planner_assigned_deck",
            "options",  # NEW FIELD
        ]
        read_only_fields = ["id"]

    def create(self, validated_data):
        """Create shed with nested options."""
        options_data = validated_data.pop("option_links", [])

        with transaction.atomic():
            shed = Shed.objects.create(**validated_data)

            # Create option assignments
            for option_data in options_data:
                ShedOptionAssignment.objects.create(shed=shed, **option_data)

        return shed

    def update(self, instance, validated_data):
        """Update shed and replace options."""
        options_data = validated_data.pop("option_links", None)

        with transaction.atomic():
            # Update shed fields
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()

            # Update options if provided
            if options_data is not None:
                # Clear existing options
                instance.option_links.all().delete()
                # Create new options
                for option_data in options_data:
                    ShedOptionAssignment.objects.create(shed=instance, **option_data)

        return instance


class CalendarEventSerializer(serializers.ModelSerializer):
    """Serializer for CalendarEvent model."""

    created_by = UserSerializer(read_only=True)
    updated_by = UserSerializer(read_only=True)
    truckload = TruckLoadSerializer(read_only=True)
    display_title = serializers.ReadOnlyField()

    class Meta:
        model = CalendarEvent
        fields = [
            "id",
            "title",
            "display_title",
            "start_dt",
            "end_dt",
            "all_day",
            "kind",
            "status",
            "truckload",
            "notes",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
            "display_title",
        ]


class LeadTimeSerializer(serializers.ModelSerializer):
    """Serializer for LeadTime model."""

    vendor = serializers.CharField(source="manufacturer.code", read_only=True)

    class Meta:
        model = LeadTime
        fields = [
            "id",
            "vendor",
            "product_line",
            "leadtime_units",
            "lead_time",
        ]
        read_only_fields = ["id"]


class SerialAliasSerializer(serializers.ModelSerializer):
    """Serializer for SerialAlias model."""

    class Meta:
        model = SerialAlias
        fields = [
            "id",
            "photo_serial",
            "actual_serial",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class OfflineSyncResponseSerializer(serializers.Serializer):
    """Serializer for the aggregated offline sync endpoint payload."""

    generated_at = serializers.DateTimeField()
    sheds = ShedSerializer(many=True)
    truckloads = TruckLoadSerializer(many=True)
    leadtimes = LeadTimeSerializer(many=True)
    events = CalendarEventSerializer(many=True)
    serial_aliases = SerialAliasSerializer(many=True)
