from django import forms
from inventory.services.set_tags import external_link
from inventory.set_tag_models import SetTagItem


class SetTagSaleForm(forms.Form):
    quantity = forms.IntegerField(min_value=1, initial=1)
    note = forms.CharField(
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3, "class": "form-control"}),
    )
    submission_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, item, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].max_value = item.quantity_available
        self.fields["quantity"].widget.attrs.update(
            {"max": item.quantity_available, "min": 1, "class": "form-control"}
        )

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity > self.fields["quantity"].max_value:
            raise forms.ValidationError("Not enough stock remains.")
        return quantity


class SetTagItemForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                css_class = "form-check-input"
            elif isinstance(field.widget, forms.Select):
                css_class = "form-select"
            else:
                css_class = "form-control"
            field.widget.attrs["class"] = css_class

    class Meta:
        model = SetTagItem
        fields = [
            "collection",
            "item_number",
            "description",
            "color",
            "ebms_po_number",
            "ebms_invoice_number",
            "marketing_link",
            "quantity_available",
            "quantity_confirmed",
            "notification_mode",
            "location",
            "vendor",
            "discount_percent",
        ]

    def clean_marketing_link(self):
        value = self.cleaned_data["marketing_link"]
        if value and not external_link(value):
            raise forms.ValidationError(
                "Use a public website, shared sheet, or folder link."
            )
        return value
