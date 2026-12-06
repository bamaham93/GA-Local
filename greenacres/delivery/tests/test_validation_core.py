import pytest

from django.test import SimpleTestCase

from greenacres.validation import ValidationResult, ValidationRule, ValidatorEngine

pytestmark = pytest.mark.ultra_fast


class PassingRule(ValidationRule):
    def validate(self, context):
        return None


class FailingRule(ValidationRule):
    def __init__(self, code, severity="warning"):
        super().__init__(severity=severity)
        self.code = code

    def validate(self, context):
        return ValidationResult(
            passed=False,
            message=f"failed:{self.code}:{context}",
            severity=self.severity,
            rule_name=self.name,
            code=self.code,
        )


class ValidationCoreTests(SimpleTestCase):
    def test_engine_collects_all_failures(self):
        engine = ValidatorEngine([FailingRule("a"), PassingRule(), FailingRule("b")])
        failures = engine.validate(context="ctx")

        self.assertEqual([failure.code for failure in failures], ["a", "b"])

    def test_has_failures_false_when_no_failures(self):
        engine = ValidatorEngine([PassingRule()])
        self.assertFalse(engine.has_failures(context="ctx"))

    def test_has_failures_true_when_failures(self):
        engine = ValidatorEngine([FailingRule("x")])
        self.assertTrue(engine.has_failures(context="ctx"))
