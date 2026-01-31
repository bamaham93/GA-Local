"""
Serializers for the GA-Local API.

These serializers define how model instances are converted to/from JSON
for the REST API endpoints.
"""

from rest_framework import serializers
from django.contrib.auth.models import User

from inventory.models import TruckLoad, Shed
from schedule.models import CalendarEvent
from leadtime.models import LeadTime
from todo.models import CashAudit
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
            "pickup_date",
            "received_date",
            "notes",
            "shed_count",
        ]
        read_only_fields = ["id", "shed_count"]

    def get_shed_count(self, obj):
        """Get the count of sheds in this truckload."""
        return obj.shed_set.count()


class ShedSerializer(serializers.ModelSerializer):
    """Serializer for Shed model."""

    load = TruckLoadSerializer(read_only=True)
    load_id = serializers.PrimaryKeyRelatedField(
        queryset=TruckLoad.objects.all(), source="load", write_only=True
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
            "siding_color",
            "trim_color",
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
        ]
        read_only_fields = ["id"]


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
        read_only_fields = ["id", "created_by", "updated_by", "created_at", "updated_at", "display_title"]


class LeadTimeSerializer(serializers.ModelSerializer):
    """Serializer for LeadTime model."""

    class Meta:
        model = LeadTime
        fields = [
            "id",
            "vendor",
            "style",
            "size",
            "current_weeks",
            "updated_date",
            "notes",
        ]
        read_only_fields = ["id"]


class CashAuditSerializer(serializers.ModelSerializer):
    """
    Serializer for CashAudit model.
    
    Note: This contains sensitive financial data and should require authentication.
    """

    user = UserSerializer(read_only=True)

    class Meta:
        model = CashAudit
        fields = [
            "id",
            "created_at",
            "user",
            "counts",
            "subtotals",
            "total",
            "ebms_balance",
            "difference",
            "notes",
        ]
        read_only_fields = ["id", "user", "created_at"]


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
