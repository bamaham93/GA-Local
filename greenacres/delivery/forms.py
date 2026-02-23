from django import forms
from django.core.exceptions import ValidationError

from inventory.models import TruckLoad


class TruckLoadDatesForm(forms.ModelForm):
    class Meta:
        model = TruckLoad
        fields = ["pickup_date", "received_date"]
        widgets = {
            "pickup_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            ),
            "received_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            ),
        }

    def clean(self):
        cleaned_data = super().clean()
        pickup = cleaned_data.get("pickup_date")
        received = cleaned_data.get("received_date")
        if received and pickup and received < pickup:
            raise ValidationError("Received date cannot be before pickup date.")
        return cleaned_data
