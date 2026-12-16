"""Decimal arithmetic for quick retail and discount estimates."""

import re
from decimal import ROUND_HALF_UP, Decimal

from django import forms
from django.core.exceptions import ValidationError

CENT = Decimal("0.01")
HUNDRED = Decimal("100")
MODES = {
    "sale": ("Find sale price", "Retail price", "Discount"),
    "retail": ("Find original retail price", "Sale price", "Discount"),
    "percent": ("Find percent of an amount", "Amount", "Percent"),
    "discount": ("Compare two prices", "Retail price", "Sale price"),
}


class CalculatorNumberField(forms.DecimalField):
    """Accept ordinary USD formatting from the POS without guessing at commas."""

    def __init__(self, *, money, **kwargs):
        super().__init__(
            min_value=0,
            max_digits=12,
            decimal_places=2,
            widget=forms.TextInput(
                attrs={
                    "class": "form-control form-control-lg",
                    "inputmode": "decimal",
                    "autocomplete": "off",
                    "maxlength": "18",
                    "placeholder": "1,000.00" if money else "20",
                }
            ),
            **kwargs,
        )
        self.money = money

    def to_python(self, value):
        if isinstance(value, str) and value.strip():
            value = value.strip()
            if self.money:
                value = value.removeprefix("$").strip()
            else:
                value = value.removesuffix("%").strip()
            if not re.fullmatch(
                r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?|\.[0-9]+", value
            ):
                raise ValidationError(
                    "Enter a non-negative number, such as 20 or 20.50."
                )
            value = value.replace(",", "")
        return super().to_python(value)


class SaleCalculatorForm(forms.Form):
    def __init__(self, *args, mode, **kwargs):
        super().__init__(*args, **kwargs)
        self.mode = mode
        _, first, second = MODES[mode]
        self.fields["amount"] = CalculatorNumberField(label=first, money=True)
        self.fields["other"] = CalculatorNumberField(
            label=second,
            money=mode == "discount",
            max_value=HUNDRED if mode in {"sale", "retail"} else None,
        )

    def clean(self):
        data = super().clean()
        if self.mode == "retail" and data.get("other") == HUNDRED:
            self.add_error(
                "other",
                "At 100% off, the sale price cannot tell you the original retail price.",
            )
        if self.mode == "discount" and data.get("amount") == 0:
            self.add_error(
                "amount",
                "Enter a retail price greater than zero to calculate a discount.",
            )
        return data

    @staticmethod
    def money(value):
        return f"${value.quantize(CENT, rounding=ROUND_HALF_UP):,.2f}"

    def result(self):
        amount = self.cleaned_data["amount"]
        other = self.cleaned_data["other"]
        if self.mode == "percent":
            return "Calculated amount", self.money(amount * other / HUNDRED), None
        if self.mode == "sale":
            sale = (amount * (HUNDRED - other) / HUNDRED).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            return (
                "Sale price",
                self.money(sale),
                f"You save {self.money(amount - sale)}.",
            )
        if self.mode == "retail":
            retail = (amount * HUNDRED / (HUNDRED - other)).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            return (
                "Estimated original retail price",
                self.money(retail),
                f"That's {self.money(retail - amount)} off.",
            )
        difference = amount - other
        percentage = (abs(difference) * HUNDRED / amount).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        if difference < 0:
            return (
                "Price increase",
                f"{percentage:,.2f}%",
                f"{self.money(abs(difference))} above retail.",
            )
        return "Discount", f"{percentage:,.2f}%", f"You save {self.money(difference)}."
