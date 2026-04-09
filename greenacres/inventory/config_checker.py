from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Protocol, Sequence

from .models import Shed


@dataclass(frozen=True)
class ConfigurationViolation:
    rule_name: str
    severity: str
    code: str
    message: str


@dataclass(frozen=True)
class SelectedOption:
    code: str
    name: str
    quantity: int = 1

    @property
    def normalized_tokens(self) -> set[str]:
        tokens = set()
        if self.code:
            tokens.add(_normalize_token(self.code))
        if self.name:
            tokens.add(_normalize_token(self.name))
        return {token for token in tokens if token}


@dataclass(frozen=True)
class ConfigurationContext:
    style_code: str | None
    style_name: str | None
    width: int | None
    length: int | None
    selected_options: tuple[SelectedOption, ...]

    @property
    def option_tokens(self) -> set[str]:
        tokens: set[str] = set()
        for option in self.selected_options:
            tokens.update(option.normalized_tokens)
        return tokens

    def has_any_option(self, *token_aliases: str) -> bool:
        aliases = {_normalize_token(alias) for alias in token_aliases}
        aliases.discard("")
        return bool(self.option_tokens & aliases)

    def quantity_for_any(self, *token_aliases: str) -> int:
        aliases = {_normalize_token(alias) for alias in token_aliases}
        aliases.discard("")
        total = 0
        for option in self.selected_options:
            if option.normalized_tokens & aliases:
                total += option.quantity
        return total


class ConfigurationRule(Protocol):
    name: str

    def validate(self, context: ConfigurationContext) -> Sequence[ConfigurationViolation]: ...


class BaseConfigurationRule:
    name = "base_rule"

    def violation(
        self,
        *,
        code: str,
        message: str,
        severity: str = "error",
    ) -> ConfigurationViolation:
        return ConfigurationViolation(
            rule_name=self.name,
            severity=severity,
            code=code,
            message=message,
        )


class StyleConstraintRule(BaseConfigurationRule):
    """Initial scaffold style-based rule(s)."""

    name = "style_constraints"

    def validate(self, context: ConfigurationContext) -> Sequence[ConfigurationViolation]:
        if context.style_code == Shed.Style.MINI_BARN and context.has_any_option("CUPOLA"):
            return [
                self.violation(
                    code="style.cupola_not_allowed",
                    message="Cupola is not available for Mini Barn style.",
                )
            ]
        return []


class DimensionConstraintRule(BaseConfigurationRule):
    """Initial scaffold dimension rule(s)."""

    name = "dimension_constraints"

    def validate(self, context: ConfigurationContext) -> Sequence[ConfigurationViolation]:
        if (
            context.width is not None
            and context.width < 10
            and context.has_any_option("DOUBLE_DOOR", "DOUBLE DOOR")
        ):
            return [
                self.violation(
                    code="dimension.double_door_requires_width_10",
                    message="Double door option requires a width of at least 10.",
                )
            ]
        return []


class SingleOptionConstraintRule(BaseConfigurationRule):
    """Initial scaffold single-option rule(s)."""

    name = "single_option_constraints"

    def validate(self, context: ConfigurationContext) -> Sequence[ConfigurationViolation]:
        if context.quantity_for_any("RIDGE_VENT", "RIDGE VENT") > 1:
            return [
                self.violation(
                    code="option.ridge_vent_multiple",
                    message="Multiple ridge vents selected — verify this is intentional.",
                    severity="warning",
                )
            ]
        return []


class CombinationConstraintRule(BaseConfigurationRule):
    """Initial scaffold multi-option combination rule(s)."""

    name = "combination_constraints"

    def validate(self, context: ConfigurationContext) -> Sequence[ConfigurationViolation]:
        if context.has_any_option("CUPOLA") and context.has_any_option(
            "SOLAR_FAN", "SOLAR FAN"
        ):
            return [
                self.violation(
                    code="combination.cupola_solar_fan_conflict",
                    message="Cupola cannot be selected together with Solar Fan.",
                )
            ]
        return []


class ConfigurationChecker:
    def __init__(self, rules: Iterable[ConfigurationRule]):
        self.rules = tuple(rules)

    def check(self, context: ConfigurationContext) -> list[ConfigurationViolation]:
        violations: list[ConfigurationViolation] = []
        for rule in self.rules:
            violations.extend(rule.validate(context))
        return violations


_DEFAULT_CHECKER = ConfigurationChecker(
    rules=(
        StyleConstraintRule(),
        DimensionConstraintRule(),
        SingleOptionConstraintRule(),
        CombinationConstraintRule(),
    )
)


def get_default_configuration_checker() -> ConfigurationChecker:
    return _DEFAULT_CHECKER


def build_configuration_context(
    object_context: Any,
    selected_options: Iterable[Any] = (),
    *,
    style: str | None = None,
    width: Any = None,
    length: Any = None,
) -> ConfigurationContext:
    style_code = style if style is not None else getattr(object_context, "style", None)
    width_value = width if width is not None else getattr(object_context, "width", None)
    length_value = length if length is not None else getattr(object_context, "length", None)

    return ConfigurationContext(
        style_code=style_code,
        style_name=_get_choice_label(Shed.Style.choices, style_code),
        width=_parse_int(width_value),
        length=_parse_int(length_value),
        selected_options=tuple(_normalize_selected_options(selected_options)),
    )


def _normalize_selected_options(selected_options: Iterable[Any]) -> Iterable[SelectedOption]:
    for selected in selected_options:
        if isinstance(selected, SelectedOption):
            yield selected
            continue

        option_obj = getattr(selected, "option", selected)
        code = getattr(option_obj, "code", None)
        name = getattr(option_obj, "name", None)
        quantity = getattr(selected, "quantity", 1)

        if isinstance(selected, dict):
            code = selected.get("code", code)
            name = selected.get("name", name)
            quantity = selected.get("quantity", quantity)

        normalized = SelectedOption(
            code=str(code or ""),
            name=str(name or ""),
            quantity=_parse_int(quantity) or 1,
        )
        if normalized.code or normalized.name:
            yield normalized


def _normalize_token(value: str) -> str:
    return "_".join(str(value).strip().upper().split())


def _parse_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _get_choice_label(choices: Iterable[tuple[str, str]], value: str | None) -> str | None:
    if value is None:
        return None
    for code, label in choices:
        if code == value:
            return str(label)
    return None
