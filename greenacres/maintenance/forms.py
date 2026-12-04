from django import forms


class DatabaseBackupEmailForm(forms.Form):
    recipient = forms.EmailField(
        label="Recipient email address",
        help_text="The compressed SQLite backup will be sent to this address.",
    )


class CaCertificateEmailForm(forms.Form):
    recipient = forms.EmailField(
        label="Recipient email address",
        help_text=(
            "The public root certificate is sent to this address as an "
            "attachment. Open it on the phone to install it."
        ),
    )


class ManagementDatabaseBackupForm(forms.Form):
    """Backup request from the management dashboard card.

    The configured backup address always receives a copy, so this form only
    collects the optional extra recipient.
    """

    additional_recipient = forms.EmailField(
        required=False,
        label="Also send a copy to (optional)",
        help_text=(
            "Leave blank to send only to the configured backup address. "
            "Add an address to send a second copy, for example to another "
            "manager who needs it."
        ),
    )
