"""Shared validation primitives for composable configuration checks."""

from dataclasses import dataclass
from typing import Any, Iterable, Optional


@dataclass
class ValidationResult:
    """Represents one validation rule outcome."""

    passed: bool
    message: str
    severity: str
    rule_name: str
    code: str = ""


class ValidationRule:
    """Base class for reusable validation rules."""

    def __init__(self, severity: str = "warning"):
        self.severity = severity

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def validate(self, context: Any) -> Optional[ValidationResult]:
        raise NotImplementedError("Subclasses must implement validate()")


class ValidatorEngine:
    """Executes a list of validation rules against a context object."""

    def __init__(self, rules: Optional[Iterable[ValidationRule]] = None):
        self.rules = list(rules or [])

    def validate(self, context: Any) -> list[ValidationResult]:
        failures: list[ValidationResult] = []
        for rule in self.rules:
            result = rule.validate(context)
            if result and not result.passed:
                failures.append(result)
        return failures

    def has_failures(self, context: Any) -> bool:
        return len(self.validate(context)) > 0
