from django import forms

from .models import LotMoveTask, LotZone


class LotMoveTaskForm(forms.ModelForm):
    """Form for creating or editing a lot move request."""

    class Meta:
        model = LotMoveTask
        fields = [
            "shed",
            "from_zone",
            "to_zone",
            "priority",
            "reason",
            "notes",
            "assigned_to",
        ]
        widgets = {
            "shed": forms.Select(attrs={"class": "form-select"}),
            "from_zone": forms.Select(attrs={"class": "form-select"}),
            "to_zone": forms.Select(attrs={"class": "form-select"}),
            "priority": forms.Select(
                attrs={"class": "form-select"},
                choices=[(i, str(i)) for i in range(1, 6)],
            ),
            "reason": forms.TextInput(attrs={"class": "form-control"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "assigned_to": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["from_zone"].queryset = LotZone.objects.filter(is_active=True)
        self.fields["to_zone"].queryset = LotZone.objects.filter(is_active=True)
        self.fields["assigned_to"].required = False

    def clean_priority(self):
        priority = self.cleaned_data.get("priority")
        if priority is not None and not (1 <= priority <= 5):
            raise forms.ValidationError("Priority must be between 1 and 5.")
        return priority

    def clean(self):
        cleaned = super().clean()
        from_zone = cleaned.get("from_zone")
        to_zone = cleaned.get("to_zone")
        if from_zone and to_zone and from_zone == to_zone:
            raise forms.ValidationError(
                "The destination zone must be different from the current zone."
            )
        return cleaned


class WorkerActionForm(forms.Form):
    """Form for workers to update the status of a move task."""

    ACTION_CHOICES = [
        ("start", "Start Move"),
        ("complete", "Complete Move"),
        ("block", "Block Move"),
        ("cancel", "Cancel"),
    ]

    action = forms.ChoiceField(choices=ACTION_CHOICES, widget=forms.HiddenInput)
    worker_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        label="Notes",
    )

    def clean(self):
        cleaned = super().clean()
        action = cleaned.get("action")
        notes = cleaned.get("worker_notes", "").strip()
        if action == "block" and not notes:
            raise forms.ValidationError(
                "A note is required when blocking a move request."
            )
        return cleaned
