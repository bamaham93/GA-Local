# inventory/forms.py
from django import forms
from django.forms import BaseInlineFormSet, ModelForm, inlineformset_factory

from .models import ShadeStructure, Shed, ShedOption, ShedOptionAssignment

US_DATE_INPUT_FORMATS = ["%m-%d-%Y", "%Y-%m-%d"]


class ShedForm(ModelForm):
    order_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format="%m-%d-%Y",
            attrs={"class": "form-control", "type": "date"},
        ),
    )
    pickup_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format="%m-%d-%Y",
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

    class Meta:
        model = Shed
        # fields = "__all__"
        exclude = [
            "reviewed_by_1",
            "reviewed_by_2",
            "reviewed_at_1",
            "reviewed_at_2",
            "options",  # through M2M
        ]
        widgets = {
            "checklist_type": forms.Select(attrs={"class": "form-control"}),
        }


class ShedOptionAssignmentForm(ModelForm):
    # Make both fields optional at the form level so blank rows don't error.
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

    class Meta:
        model = ShedOptionAssignment
        fields = ["option", "quantity", "note"]
        widgets = {
            "note": forms.TextInput(attrs={"placeholder": "Optional note"}),
        }

    def clean(self):
        cleaned = super().clean()
        option = cleaned.get("option")
        quantity = cleaned.get("quantity")
        note = cleaned.get("note")

        # If the row is completely empty, let the formset ignore it.
        if not option and not quantity and not note:
            # Mark as "to be ignored"
            self.cleaned_data["DELETE"] = True
            return cleaned

        # If an option is chosen but quantity left blank, default to 1.
        if option and not quantity:
            cleaned["quantity"] = 1

        return cleaned


class BaseShedOptionFormSet(BaseInlineFormSet):
    """
    Custom formset to:
    - Treat rows with no option as empty (deleted/ignored)
    - Never create a ShedOptionAssignment with a null option
    """

    def clean(self):
        super().clean()
        # No extra global validation for now; we just rely on per-form clean.
        # Forms that have self.cleaned_data['DELETE'] = True will be skipped on save.
        # Forms with an option selected will be saved.
        # We don't raise errors here to keep behavior simple.
        return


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
        return stripped_code


class ShadeStructureForm(ModelForm):
    order_date = forms.DateField(
        required=False,
        input_formats=US_DATE_INPUT_FORMATS,
        widget=forms.DateInput(
            format="%m-%d-%Y",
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

    class Meta:
        model = ShadeStructure
        fields = [
            "serial",
            "customer_code",
            "order_date",
            "checklist_type",
            "width",
            "length",
            "structure_style",
            "shape",
            "kit",
            "kit_width",
            "kit_length",
            "checklist_type",
            "load",
        ]
        widgets = {
            "customer_code": forms.TextInput(attrs={"class": "form-control"}),
            "checklist_type": forms.TextInput(attrs={"class": "form-control"}),
            "width": forms.TextInput(attrs={"class": "form-control"}),
            "length": forms.TextInput(attrs={"class": "form-control"}),
            "structure_style": forms.Select(attrs={"class": "form-control"}),
            "shape": forms.Select(attrs={"class": "form-control"}),
            "kit": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "kit_width": forms.TextInput(attrs={"class": "form-control"}),
            "kit_length": forms.TextInput(attrs={"class": "form-control"}),
            "checklist_type": forms.Select(attrs={"class": "form-control"}),
            "load": forms.Select(attrs={"class": "form-control"}),
        }
