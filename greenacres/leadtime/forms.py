import re

from django import forms

from .models import LeadTime, Manufacturer


class NextOrderDateForm(forms.ModelForm):
    class Meta:
        model = Manufacturer
        fields = ["next_order_date"]
        widgets = {
            "next_order_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            )
        }


class LeadTimeForm(forms.ModelForm):
    class Meta:
        model = LeadTime
        fields = ["lead_time"]
        widgets = {
            "lead_time": forms.TextInput(
                attrs={"class": "form-control", "inputmode": "numeric"}
            )
        }

    def clean_lead_time(self):
        lead_time = self.cleaned_data["lead_time"].strip()
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", lead_time)
        if not match:
            raise forms.ValidationError(
                "Enter a number or range, such as 6 or 6-8."
            )
        if match.group(2) and int(match.group(2)) < int(match.group(1)):
            raise forms.ValidationError("The end of a range cannot be before its start.")
        return lead_time
