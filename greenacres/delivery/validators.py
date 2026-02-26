"""
Load validation rules and validator service.

This module provides a pluggable validation system for TruckLoad instances.
"""
from decimal import Decimal
from typing import List, Optional
from dataclasses import dataclass


@dataclass
class ValidationResult:
    """Result of a validation rule check."""
    
    passed: bool
    message: str
    severity: str  # 'warning' or 'error'
    rule_name: str


class ValidationRule:
    """Base class for validation rules."""
    
    def __init__(self, severity: str = "warning"):
        """
        Initialize validation rule.
        
        Args:
            severity: 'warning' or 'error'
        """
        self.severity = severity
    
    def validate(self, load, items: List) -> Optional[ValidationResult]:
        """
        Validate a load with its items.
        
        Args:
            load: TruckLoad instance
            items: List of sheds/shade structures assigned to load
            
        Returns:
            ValidationResult if validation fails, None if passes
        """
        raise NotImplementedError("Subclasses must implement validate()")
    
    @property
    def name(self) -> str:
        """Return the rule name."""
        return self.__class__.__name__


class MaxLoadLengthRule(ValidationRule):
    """
    Validates that total load length does not exceed maximum.
    
    Default max is 52 feet as specified in requirements.
    """
    
    def __init__(self, max_feet: Decimal = Decimal("52"), severity: str = "warning"):
        """
        Initialize max length rule.
        
        Args:
            max_feet: Maximum load length in feet
            severity: 'warning' or 'error'
        """
        super().__init__(severity)
        self.max_feet = max_feet
    
    def validate(self, load, items: List) -> Optional[ValidationResult]:
        """
        Check if total load length exceeds maximum.
        
        Calculates effective length including margins:
        - Standard margin: 0.5 feet
        - NED margin: additional 0.25 feet
        - Uses kit dimensions if available
        """
        from delivery.services.load_planner import STANDARD_MARGIN, NED_MARGIN
        
        total_length = Decimal("0")
        
        for item in items:
            # Determine base length
            if hasattr(item, 'is_kit') and item.is_kit and item.kit_length:
                length = Decimal(item.kit_length)
            elif hasattr(item, 'kit') and item.kit and item.kit_length:
                # ShadeStructure kit
                length = Decimal(item.kit_length)
            else:
                if not item.length:
                    continue
                length = Decimal(item.length)
            
            # Add margins
            margin = STANDARD_MARGIN
            if hasattr(item, 'NED') and item.NED:
                margin += NED_MARGIN
            
            total_length += length + margin
        
        if total_length > self.max_feet:
            message = (
                f"Load {load} total length is {total_length} feet, "
                f"which exceeds the maximum of {self.max_feet} feet. "
                f"This load requires special handling."
            )
            return ValidationResult(
                passed=False,
                message=message,
                severity=self.severity,
                rule_name=self.name,
            )
        
        return None  # Validation passed


class LoadValidator:
    """
    Service for validating TruckLoad instances against multiple rules.
    """
    
    def __init__(self, rules: Optional[List[ValidationRule]] = None):
        """
        Initialize validator with rules.
        
        Args:
            rules: List of validation rules (uses defaults if None)
        """
        if rules is None:
            # Default rules
            self.rules = [
                MaxLoadLengthRule(),
            ]
        else:
            self.rules = rules
    
    def validate_load(self, load) -> List[ValidationResult]:
        """
        Validate a load against all rules.
        
        Args:
            load: TruckLoad instance
            
        Returns:
            List of ValidationResult for failed validations
        """
        # Get all items assigned to this load
        items = self._get_load_items(load)
        
        failures = []
        for rule in self.rules:
            result = rule.validate(load, items)
            if result and not result.passed:
                failures.append(result)
        
        return failures
    
    def _get_load_items(self, load) -> List:
        """
        Get all sheds and shade structures assigned to a load.

        Items that are physically stored inside another shed (contained_in_shed
        is set) are excluded so they do not count towards load length or any
        other load calculations.
        
        Args:
            load: TruckLoad instance
            
        Returns:
            List of items (Shed and ShadeStructure instances)
        """
        items = []
        
        # Get sheds - exclude those contained within another shed
        if hasattr(load, 'shed_set'):
            items.extend(list(load.shed_set.filter(contained_in_shed__isnull=True)))
        
        # Get shade structures - exclude those contained within another shed
        if hasattr(load, 'shade_structures'):
            items.extend(list(load.shade_structures.filter(contained_in_shed__isnull=True)))

        # Extra items count only when not contained in any shed
        if hasattr(load, "extra_load_items"):
            for item in load.extra_load_items.all():
                if item.contained_in_sheds.count() == 0:
                    items.append(item)

        # Shed shipment parts count only when not contained in any shed
        if hasattr(load, "shed_shipment_parts"):
            for part in load.shed_shipment_parts.all():
                if part.contained_in_sheds.count() == 0:
                    items.append(part)

        return items
    
    def has_failures(self, load) -> bool:
        """
        Check if a load has any validation failures.
        
        Args:
            load: TruckLoad instance
            
        Returns:
            True if there are validation failures
        """
        return len(self.validate_load(load)) > 0
