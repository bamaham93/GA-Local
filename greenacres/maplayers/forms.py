from django import forms

from .models import MapLayer

NEW_LAYER_VALUE = ""


class GeoJSONImportForm(forms.Form):
    target_layer = forms.ModelChoiceField(
        queryset=MapLayer.objects.all(),
        required=False,
        empty_label="Create new layer",
        label="Import into",
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    new_layer_name = forms.CharField(
        required=False,
        label="New layer name",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )
    color = forms.CharField(
        required=False,
        initial="#2563eb",
        label="Color",
        widget=forms.TextInput(attrs={"class": "form-control", "type": "color"}),
    )
    geojson_file = forms.FileField(
        label="GeoJSON file",
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": ".json,.geojson,application/geo+json,application/json"}
        ),
    )

    def clean(self):
        cleaned_data = super().clean()
        target_layer = cleaned_data.get("target_layer")
        new_layer_name = (cleaned_data.get("new_layer_name") or "").strip()
        if not target_layer and not new_layer_name:
            raise forms.ValidationError(
                "Choose an existing layer to import into, or enter a name for a new layer."
            )
        if not target_layer and MapLayer.objects.filter(name=new_layer_name).exists():
            raise forms.ValidationError(f'A layer named "{new_layer_name}" already exists.')
        cleaned_data["new_layer_name"] = new_layer_name
        return cleaned_data
