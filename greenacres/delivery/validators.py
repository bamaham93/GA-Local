"""
Load validation rules and validator service.

This module provides a pluggable validation system for TruckLoad instances.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from django.db import DatabaseError, OperationalError, ProgrammingError

from delivery.constraints import KIT_HEIGHT_INCHES
from greenacres.validation import (
    ValidationResult,
)
from greenacres.validation import ValidationRule as BaseValidationRule
from greenacres.validation import (
    ValidatorEngine,
)

DEFAULT_MAX_SHED_HEIGHT = Decimal("14.0")
DECK_LABELS = {
    "top": "top deck",
    "lower": "lower deck",
}


@dataclass
class LoadValidationContext:
    """Context used by load-specific validation rules."""

    load: object
    items: list
    deck_overrides: dict | None = None


class ValidationRule(BaseValidationRule):
    """Base class for load validation rules."""


DEFAULT_MAX_FEET = Decimal("52")


class MaxLoadLengthRule(ValidationRule):
    """
    Validates that total load length does not exceed maximum.

    Default max is 52 feet as specified in requirements.
    """

    def __init__(self, max_feet: Decimal = DEFAULT_MAX_FEET, severity: str = "warning"):
        super().__init__(severity)
        self.max_feet = max_feet

    def validate(self, context: LoadValidationContext) -> Optional[ValidationResult]:
        """Check if total load length exceeds maximum."""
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

            total_length += length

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


def item_key(item) -> str:
    return f"{item.__class__.__name__}:{item.pk}"


def get_item_effective_length(item) -> Decimal:
    """Calculate the planning length used by validation and recommendations."""
    if hasattr(item, "is_kit") and item.is_kit and item.kit_length:
        length = Decimal(item.kit_length)
    elif hasattr(item, "kit") and item.kit and item.kit_length:
        length = Decimal(item.kit_length)
    else:
        if not getattr(item, "length", None):
            return Decimal("0")
        length = Decimal(item.length)

    return length


def get_shed_planning_height(
    shed, *, height_settings=None, base_heights=None
) -> Decimal:
    from delivery.services.shed_heights import get_height_settings

    if shed.overall_height_override_inches is not None:
        return Decimal(shed.overall_height_override_inches) / Decimal(12)
    if getattr(shed, "is_kit", False):
        return Decimal(KIT_HEIGHT_INCHES) / Decimal(12)

    from delivery.services.load_planner import (
        DEFAULT_BASE_HEIGHT,
        _build_base_height_map,
        _contains_token,
        _decimal_inches_height_to_feet,
        _get_option_assignments,
        _get_wall_raise_inches_from_assignments,
    )

    height_settings = height_settings or get_height_settings()
    base_heights = base_heights or _build_base_height_map()
    base_height = base_heights.get((shed.style, shed.width))
    if base_height is None:
        base_height = base_heights.get((shed.style, None), DEFAULT_BASE_HEIGHT)
    height = _decimal_inches_height_to_feet(base_height)
    ridge_vent_add = Decimal(str(height_settings["ridge_vent_add_inches"])) / Decimal(
        12
    )
    cupola_add = Decimal(str(height_settings["cupola_add_inches"])) / Decimal(12)

    assignments = list(_get_option_assignments(shed))
    if _contains_token("ridge vent", shed.notes):
        height += ridge_vent_add
    if _contains_token("cupola", shed.notes):
        height += cupola_add

    has_ridge_vent_option = False
    has_cupola_option = False
    for assignment in assignments:
        option = getattr(assignment, "option", None)
        if _contains_token(
            "ridge vent",
            getattr(option, "name", ""),
            getattr(option, "code", ""),
            getattr(assignment, "note", ""),
        ):
            has_ridge_vent_option = True
        if _contains_token(
            "cupola",
            getattr(option, "name", ""),
            getattr(option, "code", ""),
            getattr(assignment, "note", ""),
        ):
            has_cupola_option = True
    if has_ridge_vent_option:
        height += ridge_vent_add
    if has_cupola_option:
        height += cupola_add

    wall_raise_inches = _get_wall_raise_inches_from_assignments(
        shed, assignments, int(height_settings["wall_raise_default_inches"])
    )
    if not wall_raise_inches and _contains_token("wall raise", shed.notes):
        wall_raise_inches = int(height_settings["wall_raise_default_inches"])
    if wall_raise_inches:
        height += Decimal(wall_raise_inches) / Decimal(12)
    if (shed.roofing_color or "").lower().startswith("m"):
        height += Decimal(str(height_settings["metal_roof_add_inches"])) / Decimal(12)
    return height


def get_shed_ground_height(
    shed, deck, *, height_settings=None, base_heights=None
) -> Decimal | None:
    """Return shed height plus the height of its assigned trailer deck from ground."""
    from delivery.services.shed_heights import get_height_settings

    height_settings = height_settings or get_height_settings()
    deck_key = deck if deck in {"top", "lower"} else None
    if deck_key is None:
        return None
    deck_inches = Decimal(str(height_settings[f"{deck_key}_deck_height_inches"]))
    shed_height = get_shed_planning_height(
        shed, height_settings=height_settings, base_heights=base_heights
    )
    return shed_height + deck_inches / Decimal(12)


class ConfiguredLoadRule(ValidationRule):
    def __init__(self, load_rule):
        super().__init__(load_rule.severity)
        self.load_rule = load_rule

    @property
    def name(self) -> str:
        return self.load_rule.slug

    def validate(self, context: LoadValidationContext) -> Optional[ValidationResult]:
        if self.load_rule.rule_type == "max_load_length":
            return self._validate_max_load_length(context)
        if self.load_rule.rule_type == "deck_capacity":
            return self._validate_deck_capacity(context)
        if self.load_rule.rule_type == "height_constraint":
            return self._validate_height_constraint(context)
        return None

    def _result(
        self, message: str, code: str, severity: str | None = None
    ) -> ValidationResult:
        return ValidationResult(
            passed=False,
            message=message,
            severity=severity or self.severity,
            rule_name=self.name,
            code=code,
        )

    def _validate_max_load_length(
        self, context: LoadValidationContext
    ) -> Optional[ValidationResult]:
        max_feet = self._max_load_length_limit(context)
        total_length = sum(
            (get_item_effective_length(item) for item in context.items), Decimal("0")
        )
        if total_length <= max_feet:
            return None
        return self._result(
            (
                f"Load {context.load} total length is {total_length} feet, "
                f"which exceeds the maximum of {max_feet} feet."
            ),
            "max_load_length",
        )

    def _max_load_length_limit(self, context: LoadValidationContext) -> Decimal:
        max_feet_by_shed_count = self.load_rule.config.get("max_feet_by_shed_count", {})
        if isinstance(max_feet_by_shed_count, dict):
            shed_count = self._shed_count(context)
            max_feet = max_feet_by_shed_count.get(str(shed_count))
            if max_feet not in (None, ""):
                return Decimal(str(max_feet))
        return Decimal(str(self.load_rule.config.get("max_feet", "52")))

    def _shed_count(self, context: LoadValidationContext) -> int:
        from inventory.models import Shed

        return sum(1 for item in context.items if isinstance(item, Shed))

    def _validate_deck_capacity(
        self, context: LoadValidationContext
    ) -> Optional[ValidationResult]:
        deck = self.load_rule.config.get("deck")
        usable_length = Decimal(str(self.load_rule.config.get("usable_length", "0")))
        hard_limit = Decimal(
            str(self.load_rule.config.get("hard_limit", usable_length))
        )
        configs = getattr(context.load, "item_configs", None) or {}
        if deck in ("top", "lower") and configs.get("_trailer"):
            from delivery.services.load_visualization import deck_lengths

            # Do not assume another trailer has the standard top overhang allowance.
            usable_length = hard_limit = deck_lengths(configs)[deck]
        if not deck or usable_length <= 0:
            return None

        used = Decimal("0")
        for item in context.items:
            assigned_deck = self._deck_for_item(item, context.deck_overrides or {})
            if assigned_deck == deck:
                used += get_item_effective_length(item)

        if used <= usable_length:
            return None
        deck_label = "top deck" if deck == "top" else "lower deck"
        if used > hard_limit:
            return self._result(
                (
                    f"{deck_label.title()} uses {used} feet, which exceeds the "
                    f"hard limit of {hard_limit} feet."
                ),
                f"{deck}_deck_capacity",
                severity="hard_fail",
            )
        return self._result(
            (
                f"{deck_label.title()} uses {used} feet, which exceeds the "
                f"recommended {usable_length} feet and may require an exception."
            ),
            f"{deck}_deck_capacity",
            severity="warning",
        )

    def _deck_for_item(self, item, deck_overrides: dict) -> str | None:
        key = item_key(item)
        if key in deck_overrides:
            return deck_overrides[key]
        return getattr(item, "planner_assigned_deck", None)

    def _validate_height_constraint(
        self, context: LoadValidationContext
    ) -> Optional[ValidationResult]:
        from inventory.models import Shed

        config = self.load_rule.config or {}
        offenders = []
        from delivery.services.load_planner import _build_base_height_map
        from delivery.services.shed_heights import get_height_settings

        height_settings = get_height_settings()
        base_heights = _build_base_height_map()
        for item in context.items:
            if not isinstance(item, Shed):
                continue
            max_height, deck = self._height_limit_for_item(item, context)
            configured_deck = config.get("deck")
            if configured_deck and deck != configured_deck:
                continue
            height = get_shed_planning_height(
                item, height_settings=height_settings, base_heights=base_heights
            )
            if height > max_height:
                deck_label = DECK_LABELS.get(deck)
                location = f" on the {deck_label}" if deck_label else ""
                offenders.append(
                    f"Shed {item.serial} estimated height is {height:.2f} feet"
                    f"{location}, which exceeds the maximum of {max_height} feet"
                )
        if not offenders:
            return None
        if len(offenders) == 1:
            message = f"{offenders[0]}."
        else:
            message = f"Shed height limit exceeded: {'; '.join(offenders)}."
        return self._result(message, "height_constraint")

    def _height_limit_for_item(
        self, item, context: LoadValidationContext
    ) -> tuple[Decimal, str | None]:
        config = self.load_rule.config or {}
        deck = self._deck_for_item(item, context.deck_overrides or {})
        max_height_by_deck = config.get("max_height_by_deck", {})
        if isinstance(max_height_by_deck, dict) and deck:
            deck_max_height = max_height_by_deck.get(deck)
            if deck_max_height not in (None, ""):
                return Decimal(str(deck_max_height)), deck
        return Decimal(str(config.get("max_height", DEFAULT_MAX_SHED_HEIGHT))), deck


class LoadValidator:
    """Service for validating TruckLoad instances against multiple rules."""

    def __init__(self, rules: Optional[list[ValidationRule]] = None):
        self.rules = rules if rules is not None else self._load_configured_rules()
        self.engine = ValidatorEngine(self.rules)

    def validate_load(
        self,
        load,
        extra_items: Optional[list] = None,
        deck_overrides: Optional[dict] = None,
    ) -> list[ValidationResult]:
        items = self._get_load_items(load)
        if extra_items:
            items.extend(extra_items)
        context = LoadValidationContext(
            load=load, items=items, deck_overrides=deck_overrides or {}
        )
        return self.engine.validate(context)

    def _load_configured_rules(self) -> list[ValidationRule]:
        try:
            from delivery.models import LoadRule

            configured_rules = list(LoadRule.objects.filter(enabled=True))
        except (DatabaseError, OperationalError, ProgrammingError):
            configured_rules = []

        if not configured_rules:
            return [MaxLoadLengthRule()]
        return [ConfiguredLoadRule(rule) for rule in configured_rules]

    def _get_load_items(self, load) -> list:
        """Get all relevant items assigned to a load."""
        items = []

        if hasattr(load, "shed_set"):
            items.extend(list(load.shed_set.filter(contained_in_shed__isnull=True)))

        if hasattr(load, "shade_structures"):
            items.extend(
                list(load.shade_structures.filter(contained_in_shed__isnull=True))
            )

        if hasattr(load, "extra_load_items"):
            for item in load.extra_load_items.all():
                if item.on_deck:
                    items.append(item)

        if hasattr(load, "shed_shipment_parts"):
            for part in load.shed_shipment_parts.all():
                if part.contained_in_sheds.count() == 0:
                    items.append(part)

        return items

    def has_failures(self, load) -> bool:
        return self.engine.has_failures(
            LoadValidationContext(load=load, items=self._get_load_items(load))
        )

    def has_hard_failures(
        self,
        load,
        extra_items: Optional[list] = None,
        deck_overrides: Optional[dict] = None,
    ) -> bool:
        return any(
            result.severity == "hard_fail"
            for result in self.validate_load(
                load, extra_items=extra_items, deck_overrides=deck_overrides
            )
        )
