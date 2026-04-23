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


def get_shed_readiness_issues(shed) -> list[str]:
    """
    Return a list of readiness issue descriptions for a single shed.

    Checks that the shed has all required fields populated before it can
    be confidently scheduled for pickup:
      - serial number (identifies the physical unit)
      - width and length (dimensions needed for load planning)
      - siding color, trim color, roofing color (build specification)
    """
    issues = []
    if not shed.serial:
        issues.append("missing serial number")
    if not shed.width:
        issues.append("missing width")
    if not shed.length:
        issues.append("missing length")
    if not shed.siding_color:
        issues.append("missing siding color")
    if not shed.trim_color:
        issues.append("missing trim color")
    if not shed.roofing_color:
        issues.append("missing roofing color")
    return issues


class ShedReadinessRule(ValidationRule):
    """
    Validates that all sheds on a load have the required fields populated.

    Checks each shed for: serial number, dimensions (width/length), and
    color options (siding, trim, roofing).  A single warning is raised
    that lists every non-ready shed so planners can act before scheduling.
    """

    def validate(self, context: LoadValidationContext) -> Optional[ValidationResult]:
        """Check that every shed on the load is ready for pickup."""
        problem_sheds = []
        for item in context.items:
            # Only check Shed instances (not ShadeStructure, ExtraLoadItem, etc.)
            if not hasattr(item, "siding_color"):
                continue
            issues = get_shed_readiness_issues(item)
            if issues:
                label = item.serial if item.serial else f"(shed without serial, pk={item.pk})"
                problem_sheds.append(f"{label}: {', '.join(issues)}")

        if not problem_sheds:
            return None

        count = len(problem_sheds)
        message = (
            f"{count} shed(s) on Load {context.load} have incomplete data — "
            + "; ".join(problem_sheds)
        )
        return ValidationResult(
            passed=False,
            message=message,
            severity=self.severity,
            rule_name=self.name,
            code="shed_readiness",
        )


class LoadValidator:
    """Service for validating TruckLoad instances against multiple rules."""

    def __init__(self, rules: Optional[list[ValidationRule]] = None):
        self.rules = rules if rules is not None else [MaxLoadLengthRule(), ShedReadinessRule()]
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
