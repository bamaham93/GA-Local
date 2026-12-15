from django import forms
from django.db import transaction
from django.utils import timezone
from django.utils.html import format_html
from inventory.services.set_tags import external_link
from inventory.set_tag_models import SetTagCollection, SetTagItem


class CollectionColorWidget(forms.TextInput):
    def render(self, name, value, attrs=None, renderer=None):
        return format_html(
            '{} <input type="color" value="{}" aria-label="Choose collection highlight color" '
            'onchange="this.previousElementSibling.value = this.value">',
            super().render(name, value, attrs, renderer),
            value or "#4b8b3b",
        )


class SetTagCollectionForm(forms.ModelForm):
    class Meta:
        model = SetTagCollection
        fields = "__all__"
        widgets = {"highlight_color": CollectionColorWidget()}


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
    edit_version = forms.DateTimeField(required=False, widget=forms.HiddenInput)
    stale_edit_message = "This item changed while you were editing it. Reload and check the current stock before saving."

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["edit_version"].required = True
            self.initial["edit_version"] = self.instance.updated_at.isoformat()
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
            "additional_collections",
            "item_number",
            "description",
            "color",
            "ebms_po_number",
            "ebms_invoice_number",
            "marketing_link",
            "product_url",
            "photos_url",
            "quantity_available",
            "quantity_confirmed",
            "notification_mode",
            "location",
            "vendor",
            "discount_percent",
        ]

    def clean(self):
        cleaned = super().clean()
        version = cleaned.get("edit_version")
        if (
            self.instance.pk
            and version
            and not SetTagItem.objects.filter(
                pk=self.instance.pk, updated_at=version
            ).exists()
        ):
            raise forms.ValidationError(self.stale_edit_message)
        return cleaned

    def _save_m2m(self):
        # The primary sale is already represented by collection.
        if "additional_collections" in self.cleaned_data:
            self.cleaned_data["additional_collections"] = self.cleaned_data[
                "additional_collections"
            ].exclude(pk=self.instance.collection_id)
        super()._save_m2m()

    @transaction.atomic
    def save(self, commit=True):
        if self.errors or not commit or not self.instance.pk:
            return super().save(commit=commit)
        # Check and write together, including sales made after form validation.
        values = {
            field.attname: getattr(self.instance, field.attname)
            for field in SetTagItem._meta.concrete_fields
            if field.editable
            and not field.primary_key
            and field.name in self.cleaned_data
        }
        values["updated_at"] = timezone.now()
        if not SetTagItem.objects.filter(
            pk=self.instance.pk, updated_at=self.cleaned_data["edit_version"]
        ).update(**values):
            raise forms.ValidationError(self.stale_edit_message)
        self.instance.refresh_from_db()
        self._save_m2m()
        return self.instance

    def clean_marketing_link(self):
        value = self.cleaned_data["marketing_link"]
        if value and not external_link(value):
            raise forms.ValidationError(
                "Use a public website, shared sheet, or folder link."
            )
        return value
