"""
Load validation rules and validator service.

This module provides a pluggable validation system for TruckLoad instances.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from greenacres.validation import ValidationResult, ValidationRule as BaseValidationRule, ValidatorEngine


@dataclass
class LoadValidationContext:
    """Context used by load-specific validation rules."""

    load: object
    items: list


class ValidationRule(BaseValidationRule):
    """Base class for load validation rules."""


class MaxLoadLengthRule(ValidationRule):
    """
    Validates that total load length does not exceed maximum.

    Default max is 52 feet as specified in requirements.
    """

    def __init__(self, max_feet: Decimal = Decimal("52"), severity: str = "warning"):
        super().__init__(severity)
        self.max_feet = max_feet

    def validate(self, context: LoadValidationContext) -> Optional[ValidationResult]:
        """Check if total load length exceeds maximum."""
        from delivery.services.load_planner import NED_MARGIN, STANDARD_MARGIN

        total_length = Decimal("0")

        for item in context.items:
            if hasattr(item, "is_kit") and item.is_kit and item.kit_length:
                length = Decimal(item.kit_length)
            elif hasattr(item, "kit") and item.kit and item.kit_length:
                length = Decimal(item.kit_length)
            else:
                if not item.length:
                    continue
                length = Decimal(item.length)

            margin = STANDARD_MARGIN
            if hasattr(item, "NED") and item.NED:
                margin += NED_MARGIN

            total_length += length + margin

        if total_length > self.max_feet:
            message = (
                f"Load {context.load} total length is {total_length} feet, "
                f"which exceeds the maximum of {self.max_feet} feet. "
                f"This load requires special handling."
            )
            return ValidationResult(
                passed=False,
                message=message,
                severity=self.severity,
                rule_name=self.name,
                code="max_load_length",
            )

        return None


class LoadValidator:
    """Service for validating TruckLoad instances against multiple rules."""

    def __init__(self, rules: Optional[list[ValidationRule]] = None):
        self.rules = rules if rules is not None else [MaxLoadLengthRule()]
        self.engine = ValidatorEngine(self.rules)

    def validate_load(self, load) -> list[ValidationResult]:
        context = LoadValidationContext(load=load, items=self._get_load_items(load))
        return self.engine.validate(context)

    def _get_load_items(self, load) -> list:
        """Get all relevant items assigned to a load."""
        items = []

        if hasattr(load, "shed_set"):
            items.extend(list(load.shed_set.filter(contained_in_shed__isnull=True)))

        if hasattr(load, "shade_structures"):
            items.extend(list(load.shade_structures.filter(contained_in_shed__isnull=True)))

        if hasattr(load, "extra_load_items"):
            for item in load.extra_load_items.all():
                if item.contained_in_sheds.count() == 0:
                    items.append(item)

        if hasattr(load, "shed_shipment_parts"):
            for part in load.shed_shipment_parts.all():
                if part.contained_in_sheds.count() == 0:
                    items.append(part)

        return items

    def has_failures(self, load) -> bool:
        return self.engine.has_failures(LoadValidationContext(load=load, items=self._get_load_items(load)))
