# delivery/services/load_lifecycle.py
"""
Service layer for load assignment and validation workflows.

Keeps delivery views thin: each view validates input, calls a service,
then returns a response.
"""
from __future__ import annotations

from inventory.models import TruckLoad


def validate_assignment(load: TruckLoad, user) -> None:
    """
    Run load validation after a shed is assigned or re-assigned.

    Creates a Notification for every validation failure so the user sees
    inline warnings without needing a full-page reload.
    """
    from delivery.validators import LoadValidator
    from notifications.services import NotificationService

    validator = LoadValidator()
    for failure in validator.validate_load(load):
        NotificationService.create(
            message=failure.message,
            severity=failure.severity,
            category="load_validation",
            user=user,
            context_object=load,
        )
