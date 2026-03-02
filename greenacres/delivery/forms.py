from django import forms
from django.core.exceptions import ValidationError

from inventory.models import TruckLoad

US_DATE_INPUT_FORMATS = ["%m/%d/%Y", "%m-%d-%Y", "%Y-%m-%d"]


class TruckLoadDatesForm(forms.ModelForm):
    pickup_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={"class": "form-control", "type": "date"},
        ),
    )
    received_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={"class": "form-control", "type": "date"},
        ),
    )

    class Meta:
        model = TruckLoad
        fields = ["pickup_date", "received_date"]

    def clean(self):
        cleaned_data = super().clean()
        pickup = cleaned_data.get("pickup_date")
        received = cleaned_data.get("received_date")
        if received and pickup and received < pickup:
            raise ValidationError("Received date cannot be before pickup date.")
        return cleaned_data
