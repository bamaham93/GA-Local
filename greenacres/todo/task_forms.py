from django import forms

from .models import Project, Task
from .work import store_assignees


class StyledForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
            if isinstance(field, forms.CharField) and isinstance(
                field.widget, forms.Textarea
            ):
                field.widget.attrs["rows"] = 3


class ProjectForm(StyledForm):
    def clean_name(self):
        name = self.cleaned_data["name"]
        if (
            Project.objects.filter(store=self.instance.store, name=name)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(
                "A project with this name already exists in this store."
            )
        return name

    class Meta:
        model = Project
        fields = ["name", "category", "description"]


class TaskForm(StyledForm):
    class Meta:
        model = Task
        fields = [
            "title",
            "project",
            "parent",
            "assignee",
            "priority",
            "status",
            "due_date",
            "follow_up_date",
            "next_action",
            "waiting_on",
            "customer_id",
            "description",
        ]
        widgets = {
            name: forms.DateInput(attrs={"type": "date"})
            for name in ["due_date", "follow_up_date"]
        }

    def __init__(self, *args, store, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.store = store
        self.fields["project"].queryset = Project.objects.filter(store=store)
        self.fields["parent"].queryset = Task.objects.filter(
            store=store, parent=None
        ).exclude(pk=self.instance.pk)
        self.fields["assignee"].queryset = store_assignees(store)
