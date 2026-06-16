from django import forms

from .models import MonthlyRevenue


class MonthlyRevenueForm(forms.ModelForm):
    class Meta:
        model = MonthlyRevenue
        fields = [field for field, _label in MonthlyRevenue.MONTH_FIELDS]
        labels = {field: label for field, label in MonthlyRevenue.MONTH_FIELDS}
        widgets = {
            field: forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "0",
                    "step": "0.01",
                    "inputmode": "decimal",
                }
            )
            for field, _label in MonthlyRevenue.MONTH_FIELDS
        }
