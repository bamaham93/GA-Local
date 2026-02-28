"""Composable configuration validation for shed-style products."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Iterable, Optional

from greenacres.validation import ValidationResult, ValidationRule, ValidatorEngine


@dataclass
class ShedConfigurationContext:
    style: str
    width: str
    length: str
    option_codes: set[str]
    option_names: set[str]
    is_kit: bool = False
    kit_width: str = ""
    kit_length: str = ""


def _to_decimal(value: str) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


class MaxFootprintRule(ValidationRule):
    """Warn when footprint exceeds a configured square-foot threshold."""

    def __init__(self, max_sq_ft: Decimal = Decimal("480"), severity: str = "warning"):
        super().__init__(severity)
        self.max_sq_ft = max_sq_ft

    def validate(self, context: ShedConfigurationContext) -> Optional[ValidationResult]:
        width = _to_decimal(context.width)
        length = _to_decimal(context.length)
        if width is None or length is None:
            return None

        footprint = width * length
        if footprint > self.max_sq_ft:
            return ValidationResult(
                passed=False,
                message=(
                    f"Configuration footprint ({footprint} sq ft) exceeds {self.max_sq_ft} sq ft. "
                    "Review hauling and build requirements."
                ),
                severity=self.severity,
                rule_name=self.name,
                code="shed_footprint_large",
            )
        return None


class MutuallyExclusiveOptionRule(ValidationRule):
    """Warn when conflicting options are selected together."""

    def __init__(self, conflicting_groups: Iterable[set[str]], severity: str = "warning"):
        super().__init__(severity)
        self.conflicting_groups = [set(group) for group in conflicting_groups]

    def validate(self, context: ShedConfigurationContext) -> Optional[ValidationResult]:
        for group in self.conflicting_groups:
            matched = sorted(group.intersection(context.option_codes))
            if len(matched) > 1:
                return ValidationResult(
                    passed=False,
                    message=f"Selected options conflict and should be reviewed: {', '.join(matched)}.",
                    severity=self.severity,
                    rule_name=self.name,
                    code="shed_conflicting_options",
                )
        return None


class KitDimensionConsistencyRule(ValidationRule):
    """Warn when kit toggles and kit dimensions are inconsistent."""

    def validate(self, context: ShedConfigurationContext) -> Optional[ValidationResult]:
        has_kit_option = "SOBOS" in context.option_codes or "kit" in context.option_names
        if has_kit_option and not context.is_kit:
            return ValidationResult(
                passed=False,
                message="Kit option is selected but the shed is not marked as a kit.",
                severity=self.severity,
                rule_name=self.name,
                code="shed_kit_flag_missing",
            )

        if context.is_kit and not (context.kit_width and context.kit_length):
            return ValidationResult(
                passed=False,
                message="Kit sheds should include kit width and kit length for load planning.",
                severity=self.severity,
                rule_name=self.name,
                code="shed_kit_dimensions_missing",
            )

        return None


class OptionStyleRule(ValidationRule):
    """Warn when options are uncommon for a specific style."""

    STYLE_OPTION_ALLOWLIST = {
        "DWGar": {"SONEDD4", "SODDD5", "SONEDDD6"},
    }

    def validate(self, context: ShedConfigurationContext) -> Optional[ValidationResult]:
        allowed = self.STYLE_OPTION_ALLOWLIST.get(context.style)
        if not allowed:
            return None

        deluxe_doors = {"SONED3", "SONEDD4", "SODDD5", "SONEDDD6"}
        selected_deluxe = deluxe_doors.intersection(context.option_codes)
        if selected_deluxe and not selected_deluxe.intersection(allowed):
            return ValidationResult(
                passed=False,
                message=(
                    "Selected deluxe door configuration may be incompatible with the chosen style. "
                    "Verify opening size and framing requirements."
                ),
                severity=self.severity,
                rule_name=self.name,
                code="shed_style_option_mismatch",
            )
        return None


class ShedConfigurationValidator:
    """Runs composable shed configuration checks without blocking user workflow."""

    def __init__(self, rules: Optional[list[ValidationRule]] = None):
        default_rules = [
            MutuallyExclusiveOptionRule(conflicting_groups=[{"SO8OC", "SOJ8", "SOJ8OC", "SO12OC", "SOJ12", "SOJ12OC"}]),
            KitDimensionConsistencyRule(),
            OptionStyleRule(),
            MaxFootprintRule(),
        ]
        self.rules = rules if rules is not None else default_rules
        self.engine = ValidatorEngine(self.rules)

    def validate(self, context: ShedConfigurationContext) -> list[ValidationResult]:
        return self.engine.validate(context)


def build_shed_configuration_context(shed, option_assignments=None) -> ShedConfigurationContext:
    """Build a validator context from a `Shed` model instance."""
    if option_assignments is None:
        option_assignments = shed.option_links.select_related("option").all()

    option_codes = {
        (assignment.option.code or "").strip().upper()
        for assignment in option_assignments
        if assignment.option and assignment.option.code
    }
    option_names = {
        (assignment.option.name or "").strip().lower()
        for assignment in option_assignments
        if assignment.option and assignment.option.name
    }

    return ShedConfigurationContext(
        style=shed.style,
        width=shed.width,
        length=shed.length,
        option_codes=option_codes,
        option_names=option_names,
        is_kit=shed.is_kit,
        kit_width=shed.kit_width or "",
        kit_length=shed.kit_length or "",
    )
