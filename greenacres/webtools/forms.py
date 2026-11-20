from django import forms
from django.utils import timezone

from stores.models import Store


COUNT_INPUT_CLASS = "form-control"
MAX_COUNT_EXPORT_BYTES = 50 * 1024 * 1024


class WarehouseLabelMixin:
    """Require users to state which warehouse an EBMS export came from."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["warehouse"].queryset = Store.objects.filter(active=True)


class InventoryCountManualForm(WarehouseLabelMixin, forms.Form):
    warehouse = forms.ModelChoiceField(
        queryset=Store.objects.none(),
        empty_label="Choose the warehouse shown in EBMS",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    product_id = forms.CharField(
        label="Product ID",
        max_length=120,
        required=False,
        widget=forms.TextInput(
            attrs={"class": COUNT_INPUT_CLASS, "placeholder": "Example: BD-CU-HO-TG"}
        ),
    )

    def _quantity_field(label):
        return forms.DecimalField(
            label=label,
            max_digits=14,
            decimal_places=3,
            required=True,
            initial=0,
            widget=forms.NumberInput(
                attrs={"class": COUNT_INPUT_CLASS, "step": "any", "inputmode": "decimal"}
            ),
        )

    processed = _quantity_field("Processed")
    ordered_in = _quantity_field("Ordered in")
    received = _quantity_field("Received")
    ordered_out = _quantity_field("Ordered out")
    shipped = _quantity_field("Shipped")
    net_ordered = _quantity_field("Net ordered")
    on_hand = _quantity_field("On hand")


class InventoryCountImportForm(WarehouseLabelMixin, forms.Form):
    warehouse = forms.ModelChoiceField(
        queryset=Store.objects.none(),
        empty_label="Choose the warehouse shown in EBMS",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    export_date = forms.DateField(
        label="EBMS export date",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
    )
    export_file = forms.FileField(
        label="Count export (CSV or tab-delimited text)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".csv,.txt,text/csv,text/plain"}),
    )

    def clean_export_file(self):
        export_file = self.cleaned_data["export_file"]
        if export_file.size > MAX_COUNT_EXPORT_BYTES:
            raise forms.ValidationError("The export must be 50 MB or smaller.")
        return export_file

