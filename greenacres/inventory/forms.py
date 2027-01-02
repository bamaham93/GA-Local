# inventory/forms.py
from django import forms
from django.core.validators import FileExtensionValidator
from django.db.models import Q
from django.forms import BaseInlineFormSet, ModelForm, inlineformset_factory
from leadtime.models import Manufacturer

from .config_checker import (
    build_configuration_context,
    get_default_configuration_checker,
)
from .models import (
    ChecklistVariant,
    ExtraLoadItem,
    ShadeStructure,
    Shed,
    ShedOption,
    ShedOptionAssignment,
)

US_DATE_INPUT_FORMATS = ["%m-%d-%Y", "%Y-%m-%d"]
HTML5_DATE_FORMAT = "%Y-%m-%d"


class ActiveManufacturerFormMixin:
    """Keep inactive vendors out of new entry while preserving old assignments."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "manufacturer" in self.fields:
            self.fields["manufacturer"].queryset = Manufacturer.selectable(
                getattr(self.instance, "manufacturer_id", None)
            )


class ShedForm(ActiveManufacturerFormMixin, ModelForm):
    order_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format=HTML5_DATE_FORMAT,
            attrs={"class": "form-control", "type": "date"},
        ),
    )
    pickup_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format=HTML5_DATE_FORMAT,
            attrs={"class": "form-control", "type": "date"},
        ),
    )

    # Override serial field to make it optional
    serial = forms.CharField(
        max_length=10,
        required=False,
        help_text="Leave blank to auto-generate (format: LS{YY}4{NNN}, e.g., LS264021)",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Auto-generated if blank (e.g., LS264021)",
                "class": "form-control",
            }
        ),
    )

    # Make checklist_type optional in the form; default is applied in clean if omitted.
    checklist_type = forms.ChoiceField(
        choices=ChecklistVariant.choices,
        required=False,
        initial=ChecklistVariant.ORDERED_SHED,
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = Shed
        # fields = "__all__"
        exclude = [
            "sale_type",  # Internal classification; the model default is UNKNOWN.
            "reviewed_by_1",
            "reviewed_by_2",
            "reviewed_at_1",
            "reviewed_at_2",
            "options",  # through M2M
            # Legacy roof metadata remains stored but is not editable as paint.
            "roofing_custom_paint_code",
            "roofing_custom_paint_name",
            "sale_type",  # captured by the order and sale workflows
        ]
        widgets = {
            "customer_code": forms.TextInput(attrs={"class": "form-control"}),
            "width": forms.Select(attrs={"class": "form-control"}),
            "length": forms.Select(attrs={"class": "form-control"}),
            "style": forms.Select(attrs={"class": "form-control"}),
            "NED": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "siding_painted": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "lp_smart_siding": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "siding_color": forms.Select(attrs={"class": "form-control"}),
            "trim_color": forms.Select(attrs={"class": "form-control"}),
            "window_trim_color": forms.Select(attrs={"class": "form-control"}),
            "window_grid_color": forms.Select(attrs={"class": "form-control"}),
            "shutter_color": forms.Select(attrs={"class": "form-control"}),
            "door_color": forms.Select(attrs={"class": "form-control"}),
            "roofing_color": forms.Select(attrs={"class": "form-control"}),
            "door_location": forms.Select(attrs={"class": "form-control"}),
            "status": forms.Select(attrs={"class": "form-control"}),
            "load": forms.Select(attrs={"class": "form-control"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": "3"}),
            "planner_assigned_deck": forms.Select(attrs={"class": "form-control"}),
            "website_url": forms.URLInput(attrs={"class": "form-control"}),
            "kit_width": forms.TextInput(attrs={"class": "form-control"}),
            "kit_length": forms.TextInput(attrs={"class": "form-control"}),
            "contained_in_shed": forms.Select(attrs={"class": "form-control"}),
            "store": forms.Select(attrs={"class": "form-control"}),
            "manufacturer": forms.Select(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .custom_paint import PAINT_COMPONENTS

        paint_components = [item for item in PAINT_COMPONENTS if item[0] != "roofing"]
        for part, label, _ in paint_components:
            for suffix in ("code", "name"):
                name = f"{part}_custom_paint_{suffix}"
                self.fields[name] = forms.CharField(
                    required=False,
                    strip=False,
                    label=f"{label} custom paint color {suffix}",
                    widget=forms.TextInput(
                        attrs={
                            "class": "form-control",
                            "data-custom-paint-for": self[f"{part}_color"].html_name,
                        }
                    ),
                )
        custom_names = {
            f"{part}_custom_paint_{suffix}"
            for part, _, _ in paint_components
            for suffix in ("code", "name")
        }
        ordered = []
        for name in self.fields:
            if name in custom_names:
                continue
            ordered.append(name)
            if name in {f"{part}_color" for part, _, _ in paint_components}:
                part = name.removesuffix("_color")
                ordered.extend(
                    [f"{part}_custom_paint_code", f"{part}_custom_paint_name"]
                )
        self.order_fields(ordered)
        if not self.is_bound and not self.instance.pk:
            self.initial.setdefault("status", Shed.Status.TO_ORDER)
            self.initial.setdefault("planner_assigned_deck", "lower")

    def clean_checklist_type(self):
        return self.cleaned_data.get("checklist_type") or ChecklistVariant.ORDERED_SHED

    def clean(self):
        cleaned_data = super().clean()

        # A hidden or stale posted paint identification must not attach to a
        # standard color. Roof metadata is excluded from this form altogether.
        from .custom_paint import PAINT_COMPONENTS

        for part, _, _ in PAINT_COMPONENTS:
            if part != "roofing" and cleaned_data.get(f"{part}_color") != "custom":
                for suffix in ("code", "name"):
                    cleaned_data[f"{part}_custom_paint_{suffix}"] = ""

        # Validate color selections against siding type
        siding_painted = cleaned_data.get("siding_painted", True)
        color_field_names = [
            "siding_color",
            "trim_color",
            "window_trim_color",
            "shutter_color",
            "door_color",
        ]
        if siding_painted:
            for field in color_field_names:
                value = cleaned_data.get(field)
                if value and value in Shed.VINYL_ONLY_COLORS:
                    self.add_error(
                        field,
                        f"{Shed.Color(value).label} is a vinyl-only color and cannot be used on a painted shed.",
                    )

        checker = get_default_configuration_checker()
        instance = self.instance or Shed()

        selected_options = ()
        if instance.pk:
            selected_options = instance.option_links.select_related("option").all()

        context = build_configuration_context(
            object_context=instance,
            selected_options=selected_options,
            style=cleaned_data.get("style"),
            width=cleaned_data.get("width"),
            length=cleaned_data.get("length"),
        )

        for violation in checker.check(context):
            if violation.severity == "error":
                self.add_error(None, f"{violation.message} [{violation.code}]")

        return cleaned_data


class ShedOptionAssignmentForm(ModelForm):
    # Keep option, quantity, and color fields optional so blank rows don't error.
    option = forms.ModelChoiceField(
        queryset=ShedOption.objects.order_by("name"),
        required=False,
        widget=forms.Select(attrs={"class": "w-full"}),
    )
    quantity = forms.IntegerField(
        min_value=1,
        required=False,
        widget=forms.NumberInput(attrs={"min": 1}),
    )
    color = forms.ChoiceField(
        choices=[("", "---------"), *Shed.Color.choices],
        required=False,
        widget=forms.Select(attrs={"class": "w-full"}),
    )
    window_grid_color = forms.ChoiceField(
        choices=[("", "---------"), *ShedOptionAssignment.WindowGridColor.choices],
        required=False,
        widget=forms.Select(attrs={"class": "w-full"}),
    )

    class Meta:
        model = ShedOptionAssignment
        fields = ["option", "quantity", "color", "window_grid_color", "note"]
        widgets = {
            "note": forms.TextInput(attrs={"placeholder": "Optional note"}),
        }

    def clean(self):
        cleaned = super().clean()
        option = cleaned.get("option")
        quantity = cleaned.get("quantity")
        note = cleaned.get("note")

        if cleaned.get("DELETE"):
            return cleaned

        if option is None:
            if "option" not in self.errors and (
                self.instance.pk
                or quantity is not None
                or note
                or cleaned.get("color")
                or cleaned.get("window_grid_color")
            ):
                self.add_error("option", "Choose an option for this row.")
            return cleaned

        # Only color-specific option rows retain a color. This also clears a
        # stale value if someone changes Window Box to a different option.
        if option.name.casefold() != "window box":
            cleaned["color"] = ""
            cleaned["window_grid_color"] = ""

        # If an option is chosen but quantity left blank, default to 1.
        if option and not quantity:
            cleaned["quantity"] = 1

        if option and not (note or "").strip() and option.default_note:
            cleaned["note"] = option.default_note

        return cleaned


class BaseShedOptionFormSet(BaseInlineFormSet):
    """
    Custom formset to:
    - Check selected options against the shed configuration
    """

    def __init__(self, *args, parent_form: forms.Form | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.parent_form = parent_form

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        checker = get_default_configuration_checker()
        selected_options = []

        for form in self.forms:
            cleaned_data = getattr(form, "cleaned_data", None) or {}
            if cleaned_data.get("DELETE"):
                continue
            option = cleaned_data.get("option")
            if not option:
                continue
            selected_options.append(
                {
                    "code": option.code,
                    "name": option.name,
                    "quantity": cleaned_data.get("quantity") or 1,
                }
            )

        parent_cleaned_data = (
            getattr(self.parent_form, "cleaned_data", {}) if self.parent_form else {}
        )

        context = build_configuration_context(
            object_context=self.instance or Shed(),
            selected_options=selected_options,
            style=parent_cleaned_data.get("style"),
            width=parent_cleaned_data.get("width"),
            length=parent_cleaned_data.get("length"),
        )

        violation_messages = []
        for violation in checker.check(context):
            if violation.severity != "error":
                continue
            message = f"{violation.message} [{violation.code}]"
            violation_messages.append(message)
            if self.parent_form is not None:
                # Also surface the error on the parent form so it appears in non_field_errors()
                self.parent_form.add_error(None, message)

        if violation_messages:
            # Raise so the formset's non_form_errors() is populated for display
            raise forms.ValidationError(violation_messages)


ShedOptionFormSet = inlineformset_factory(
    parent_model=Shed,
    model=ShedOptionAssignment,
    form=ShedOptionAssignmentForm,
    formset=BaseShedOptionFormSet,
    extra=5,  # a few empty rows, not a wall of them
    can_delete=True,
)


class ShedSoldForm(forms.Form):
    """
    Form for marking a shed as sold with customer code.
    """

    customer_code = forms.CharField(
        max_length=10,
        required=True,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter customer code",
                "required": "required",
                "style": "text-transform: uppercase;",
                "oninput": "this.value = this.value.toUpperCase();",
            }
        ),
        error_messages={"required": "Customer code is required to sell a shed."},
    )

    def clean_customer_code(self):
        """
        Normalize and validate the customer code to ensure it is not
        composed of only whitespace.
        """
        code = self.cleaned_data.get("customer_code", "")
        # Strip leading and trailing whitespace
        stripped_code = code.strip()
        if not stripped_code:
            raise forms.ValidationError(
                "Customer code cannot be empty or only whitespace."
            )
        return stripped_code.upper()


class ShedCopyToOrderForm(ShedSoldForm):
    """
    Form for copying an existing shed into the order workflow.
    """

    customer_code = forms.CharField(
        max_length=10,
        required=True,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter customer code",
                "required": "required",
                "style": "text-transform: uppercase;",
                "oninput": "this.value = this.value.toUpperCase();",
            }
        ),
        error_messages={"required": "Customer code is required to order a copy."},
    )


class ShadeStructureForm(ActiveManufacturerFormMixin, ModelForm):
    order_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format=HTML5_DATE_FORMAT,
            attrs={"class": "form-control", "type": "date"},
        ),
    )

    """
    Form for creating and editing shade structures.
    Much simpler than ShedForm - no options system.
    """

    # Override serial field to make it optional
    serial = forms.CharField(
        max_length=10,
        required=False,
        help_text="Leave blank to auto-generate (format: CL{YY}{STORE}{NNN}, e.g., CL264001)",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Auto-generated if blank (e.g., CL264001)",
                "class": "form-control",
            }
        ),
    )

    # Make checklist_type optional in the form; default is applied in clean if omitted.
    checklist_type = forms.ChoiceField(
        choices=ChecklistVariant.choices,
        required=False,
        initial=ChecklistVariant.ORDERED_SHED,
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = ShadeStructure
        fields = [
            "serial",
            "customer_code",
            "order_date",
            "checklist_type",
            "manufacturer",
            "store",
            "width",
            "length",
            "structure_style",
            "shape",
            "kit",
            "kit_width",
            "kit_length",
            "contained_in_shed",
            "load",
        ]
        widgets = {
            "customer_code": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "style": "text-transform: uppercase;",
                    "oninput": "this.value = this.value.toUpperCase();",
                }
            ),
            "width": forms.TextInput(attrs={"class": "form-control"}),
            "length": forms.TextInput(attrs={"class": "form-control"}),
            "structure_style": forms.Select(attrs={"class": "form-control"}),
            "shape": forms.Select(attrs={"class": "form-control"}),
            "kit": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "kit_width": forms.TextInput(attrs={"class": "form-control"}),
            "kit_length": forms.TextInput(attrs={"class": "form-control"}),
            "store": forms.Select(attrs={"class": "form-control"}),
            "manufacturer": forms.Select(attrs={"class": "form-control"}),
            "contained_in_shed": forms.Select(attrs={"class": "form-control"}),
            "load": forms.Select(attrs={"class": "form-control"}),
        }

    def clean_checklist_type(self):
        return self.cleaned_data.get("checklist_type") or ChecklistVariant.ORDERED_SHED


class ExtraLoadItemForm(ActiveManufacturerFormMixin, ModelForm):
    width = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=8,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    length = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=8,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )

    checklist_type = forms.ChoiceField(
        choices=ChecklistVariant.choices,
        required=False,
        initial=ChecklistVariant.ORDERED_SHED,
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = ExtraLoadItem
        fields = [
            "po_number",
            "name",
            "category",
            "checklist_type",
            "serial",
            "customer_code",
            "manufacturer",
            "width",
            "length",
            "store",
            "load",
            "contained_in_sheds",
            "notes",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-control"}),
            "serial": forms.TextInput(attrs={"class": "form-control"}),
            "customer_code": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "style": "text-transform: uppercase;",
                    "oninput": "this.value = this.value.toUpperCase();",
                }
            ),
            "width": forms.TextInput(attrs={"class": "form-control"}),
            "length": forms.TextInput(attrs={"class": "form-control"}),
            "store": forms.Select(attrs={"class": "form-control"}),
            "manufacturer": forms.Select(attrs={"class": "form-control"}),
            "po_number": forms.TextInput(attrs={"class": "form-control"}),
            "load": forms.Select(attrs={"class": "form-control"}),
            "contained_in_sheds": forms.SelectMultiple(
                attrs={"class": "form-control", "size": 6}
            ),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["load"]
        field.queryset = field.queryset.filter(
            Q(received_date__isnull=True) | Q(pk=self.instance.load_id)
        ).order_by("-year", "-load_number")
        field.empty_label = "Unassigned"
        self.fields["contained_in_sheds"].queryset = Shed.objects.filter(
            Q(load__received_date__isnull=True, load__isnull=False)
            | Q(load_id=self.instance.load_id, load__isnull=False)
        ).order_by("serial")
        if self.instance.pk and not self.instance.outstanding:
            field.disabled = self.fields["contained_in_sheds"].disabled = True

    def clean_po_number(self):
        return self.cleaned_data["po_number"].strip().upper()

    def clean_width(self):
        value = self.cleaned_data["width"]
        return "" if value is None else str(value)

    def clean_length(self):
        value = self.cleaned_data["length"]
        return "" if value is None else str(value)

    def clean_checklist_type(self):
        return self.cleaned_data.get("checklist_type") or ChecklistVariant.ORDERED_SHED

    def clean(self):
        cleaned_data = super().clean()
        load = cleaned_data.get("load")
        sheds = cleaned_data.get("contained_in_sheds")
        if sheds and (not load or any(shed.load_id != load.pk for shed in sheds)):
            self.add_error(
                "contained_in_sheds",
                "Choose only sheds on the selected load, or clear the selection for on-deck cargo.",
            )
        return cleaned_data


class POShippingPdfImportForm(forms.Form):
    pdf = forms.FileField(
        label="PO Shipping PDF",
        validators=[FileExtensionValidator(["pdf"])],
        widget=forms.ClearableFileInput(
            attrs={
                "accept": "application/pdf,.pdf",
                "class": "form-control",
            }
        ),
    )
