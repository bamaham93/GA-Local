from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from inventory.models import TrailerProfile, TruckLoad, TruckLoadDriver

US_DATE_INPUT_FORMATS = ["%m/%d/%Y", "%m-%d-%Y", "%Y-%m-%d"]

# Earliest year allowed when creating a load; adjust as the business needs historical data
_MIN_LOAD_YEAR = 2020


class TruckLoadCreateForm(forms.ModelForm):
    year = forms.IntegerField(
        min_value=_MIN_LOAD_YEAR,
        widget=forms.NumberInput(attrs={"class": "form-control", "id": "id_year"}),
    )
    load_number = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "id": "id_load_number"}
        ),
    )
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
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    class Meta:
        model = TruckLoad
        fields = ["year", "load_number", "pickup_date", "received_date", "notes"]

    def clean(self):
        cleaned_data = super().clean()
        pickup = cleaned_data.get("pickup_date")
        received = cleaned_data.get("received_date")
        if received and pickup and received < pickup:
            raise ValidationError("Received date cannot be before pickup date.")
        year = cleaned_data.get("year")
        load_number = cleaned_data.get("load_number")
        if year and load_number:
            if TruckLoad.objects.filter(year=year, load_number=load_number).exists():
                raise ValidationError(
                    f"Load {year}-{load_number} already exists. "
                    "Please choose a different load number."
                )
        return cleaned_data


class TruckLoadDatesForm(forms.ModelForm):
    ordered = forms.BooleanField(
        required=False,
        label="Ordered",
        # Unticking later does not move the sheds back, so ask before saving.
        widget=forms.CheckboxInput(
            attrs={
                "class": "form-check-input",
                "data-autosave-confirm": (
                    "Mark this load as ordered? "
                    "Its To Order sheds will move to Ordered."
                ),
            }
        ),
    )
    order_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format="%Y-%m-%d",
            attrs={"class": "form-control", "type": "date"},
        ),
    )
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
        fields = ["ordered", "order_date", "pickup_date", "received_date"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The planning dashboard only shows pickup and received dates. An unchecked
        # box is never posted, so order_date tells us whether the order fields were
        # on the page. Without this, saving there would clear them.
        if self.is_bound and self.add_prefix("order_date") not in self.data:
            del self.fields["ordered"], self.fields["order_date"]

    def clean(self):
        cleaned_data = super().clean()
        pickup = cleaned_data.get("pickup_date")
        received = cleaned_data.get("received_date")
        if received and "pickup_date" not in self.errors:
            if not pickup:
                self.add_error("received_date", "Set the pickup date first.")
            elif received < pickup:
                self.add_error("received_date", "Cannot be before the pickup date.")
        return cleaned_data


class DriverChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, driver):
        return (
            driver.display_name
            if driver.active
            else f"{driver.display_name} (inactive)"
        )


class TruckLoadDriverForm(forms.Form):
    driver = DriverChoiceField(
        queryset=TruckLoadDriver.objects.none(),
        required=False,
        empty_label="Unassigned",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, load, lock=False, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = TruckLoadDriver.objects.filter(Q(active=True) | Q(pk=load.driver_id))
        self.fields["driver"].queryset = (
            queryset.select_for_update() if lock else queryset
        )
        self.initial.setdefault("driver", load.driver_id)

    def clean_driver(self):
        # Only an explicitly submitted empty choice clears the assignment.
        if self.add_prefix("driver") not in self.data:
            raise ValidationError("Select a driver or Unassigned.")
        return self.cleaned_data["driver"]


class TrailerProfileForm(forms.ModelForm):
    class Meta:
        model = TrailerProfile
        fields = (
            "name",
            "top_length_ft",
            "lower_length_ft",
            "top_height_inches",
            "lower_height_inches",
        )

    def clean_name(self):
        name = self.cleaned_data["name"]
        if (
            TrailerProfile.objects.filter(name__iexact=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise ValidationError("A trailer with this name already exists.")
        return name

    def clean(self):
        data = super().clean()
        for deck in ("top", "lower"):
            for suffix in ("length_ft", "height_inches"):
                key = f"{deck}_{suffix}"
                if key in data and data[key] <= 0:
                    self.add_error(key, "Deck dimensions must be greater than zero.")
        return data
