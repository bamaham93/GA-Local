from django import forms

from .models import Manufacturer


class NextOrderDateForm(forms.ModelForm):
    class Meta:
        model = Manufacturer
        fields = ["next_order_date"]
        widgets = {
            "next_order_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            )
        }
