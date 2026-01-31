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

    class Meta:
        model = TruckLoad
        fields = [
            "id",
            "year",
            "load_number",
            "pickup_date",
            "received_date",
            "shed_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class ShedSerializer(serializers.ModelSerializer):
    """Serializer for Shed model."""

    truckload = TruckLoadSerializer(read_only=True)
    truckload_id = serializers.PrimaryKeyRelatedField(
        queryset=TruckLoad.objects.all(), source="truckload", write_only=True
    )

    class Meta:
        model = Shed
        fields = [
            "id",
            "serial",
            "width",
            "length",
            "style",
            "status",
            "color",
            "location",
            "price",
            "sale_date",
            "customer_name",
            "customer_phone",
            "notes",
            "truckload",
            "truckload_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class CalendarEventSerializer(serializers.ModelSerializer):
    """Serializer for CalendarEvent model."""

    created_by = UserSerializer(read_only=True)
    updated_by = UserSerializer(read_only=True)

    class Meta:
        model = CalendarEvent
        fields = [
            "id",
            "title",
            "description",
            "event_type",
            "event_date",
            "status",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_by", "updated_by", "created_at", "updated_at"]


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
            "date",
            "user",
            "cash_counts",
            "total_cash",
            "created_at",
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
