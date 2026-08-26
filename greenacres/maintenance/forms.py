from django import forms


class DatabaseBackupEmailForm(forms.Form):
    recipient = forms.EmailField(
        label="Recipient email address",
        help_text="The compressed SQLite backup will be sent to this address.",
    )
