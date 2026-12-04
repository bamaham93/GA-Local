import re

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .models import UserEmailCredential

User = get_user_model()


def parse_email_recipients(value: str) -> list[str]:
    recipients = [
        recipient.strip()
        for recipient in re.split(r"[,;\s]+", value or "")
        if recipient.strip()
    ]
    invalid_recipients = []
    for recipient in recipients:
        try:
            validate_email(recipient)
        except ValidationError:
            invalid_recipients.append(recipient)
    if invalid_recipients:
        raise forms.ValidationError(
            "Enter valid To email address(es): "
            + ", ".join(invalid_recipients)
            + "."
        )
    return recipients


class UserEmailCredentialForm(forms.Form):
    sender_email = forms.EmailField(
        label="Sender email",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    app_password = forms.CharField(
        label="Google App Password",
        required=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-control",
                "autocomplete": "new-password",
                "placeholder": "Leave blank to keep the current app password",
            }
        ),
    )
    is_enabled = forms.BooleanField(
        label="Enable SMTP sending",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance = instance
        if instance:
            self.fields["sender_email"].initial = instance.sender_email
            self.fields["is_enabled"].initial = instance.is_enabled

    def clean(self):
        cleaned = super().clean()
        if not self.instance and not cleaned.get("app_password"):
            self.add_error("app_password", "Enter the Google App Password.")
        return cleaned

    def clean_app_password(self):
        app_password = self.cleaned_data.get("app_password", "")
        return "".join(app_password.split())

    def save_for_user(self, user):
        credential = self.instance or UserEmailCredential(user=user)
        credential.sender_email = self.cleaned_data["sender_email"]
        credential.is_enabled = self.cleaned_data["is_enabled"]
        app_password = self.cleaned_data.get("app_password", "")
        if app_password:
            credential.set_app_password(app_password)
        credential.save()
        return credential


class StaffUserEmailCredentialForm(UserEmailCredentialForm):
    user = forms.ModelChoiceField(
        label="CrossCut user",
        queryset=User.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    field_order = ["user", "sender_email", "app_password", "is_enabled"]

    def __init__(self, *args, instance=None, **kwargs):
        super().__init__(*args, instance=instance, **kwargs)
        self.fields["user"].queryset = User.objects.order_by("username")
        if instance:
            self.fields["user"].initial = instance.user

    def save(self):
        return self.save_for_user(self.cleaned_data["user"])


class EmailCredentialTestForm(forms.Form):
    recipient = forms.CharField(
        label="Send test to",
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "optional@greenacres.info",
            }
        ),
    )
    body = forms.CharField(
        label="Message",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control font-monospace",
                "rows": 10,
            }
        ),
    )

    def clean_recipient(self):
        return parse_email_recipients(self.cleaned_data.get("recipient", ""))
