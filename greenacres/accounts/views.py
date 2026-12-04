from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ImproperlyConfigured
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views.generic import CreateView

from allauth.socialaccount.models import SocialAccount

from inventory.services.operational_notifications import (
    send_sold_shed_ntfy_test,
    send_sold_shed_workflow_test_email,
)

from .forms import EmailCredentialTestForm, UserEmailCredentialForm
from .models import UserEmailCredential
from .services import (
    build_user_smtp_test_email,
    format_email_recipients,
    send_user_email_credential_test,
)


class SignUpView(CreateView):
    form_class = UserCreationForm
    success_url = reverse_lazy("login")
    template_name = "registration/signup.html"


@login_required
def account_profile(request):
    google_account = (
        SocialAccount.objects.filter(user=request.user, provider="google")
        .order_by("-last_login")
        .first()
    )
    credential = UserEmailCredential.objects.filter(user=request.user).first()
    credential_form = UserEmailCredentialForm(instance=credential)
    test_initial = {"recipient": request.user.email or request.user.username}
    if credential:
        _subject, test_initial["body"] = build_user_smtp_test_email(
            credential=credential,
            actor=request.user,
            recipients=[test_initial["recipient"]],
        )
    test_form = EmailCredentialTestForm(initial=test_initial)
    if request.method == "POST":
        action = request.POST.get("action", "save_email_credential")
        if action == "test_email_credential":
            test_form = EmailCredentialTestForm(request.POST)
            if not credential:
                messages.error(
                    request, "Save an SMTP credential before sending a test."
                )
            elif test_form.is_valid():
                recipients = test_form.cleaned_data["recipient"]
                if not recipients:
                    test_form.add_error(
                        "recipient", "Enter at least one To email address."
                    )
                    messages.error(request, "Enter at least one To email address.")
                else:
                    accepted, sent_count, error_message = (
                        send_user_email_credential_test(
                            credential=credential,
                            actor=request.user,
                            recipients=recipients,
                            body=test_form.cleaned_data["body"],
                        )
                    )
                    if accepted:
                        messages.success(
                            request,
                            (
                                "SMTP server accepted "
                                f"{sent_count} test message(s) to "
                                f"{format_email_recipients(recipients)}."
                            ),
                        )
                    else:
                        messages.error(request, error_message)
        elif action == "test_sold_shed_email_credential":
            test_form = EmailCredentialTestForm(request.POST)
            if test_form.is_valid():
                result = send_sold_shed_workflow_test_email(
                    user=request.user,
                    extra_targets=test_form.cleaned_data["recipient"],
                )
                if result["accepted"]:
                    messages.success(
                        request,
                        (
                            "SMTP server accepted the sold-shed workflow test email to "
                            f"{format_email_recipients(result['targets'])}."
                        ),
                    )
                else:
                    messages.error(request, result["message"])
        elif action == "test_sold_shed_ntfy":
            if not request.user.is_staff:
                messages.error(
                    request,
                    "Only staff users can send shared ntfy test notifications.",
                )
            else:
                delivery = send_sold_shed_ntfy_test()
                if delivery.status == delivery.Status.SENT:
                    messages.success(
                        request,
                        f"TEST ntfy notification sent to {delivery.target}.",
                    )
                elif delivery.status == delivery.Status.SKIPPED:
                    messages.error(
                        request,
                        (
                            "TEST ntfy notification was skipped: "
                            f"{delivery.error or 'check ntfy settings'}"
                        ),
                    )
                else:
                    messages.error(
                        request,
                        (
                            f"TEST ntfy notification failed for {delivery.target}: "
                            f"{delivery.error or 'unknown error'}"
                        ),
                    )
        else:
            credential_form = UserEmailCredentialForm(request.POST, instance=credential)
            if credential_form.is_valid():
                try:
                    credential = credential_form.save_for_user(request.user)
                except ImproperlyConfigured as exc:
                    messages.error(request, str(exc))
                else:
                    messages.success(request, "SMTP credential saved.")
                    credential_form = UserEmailCredentialForm(instance=credential)

    return render(
        request,
        "accounts/profile.html",
        {
            "google_account": google_account,
            "email_credential": credential,
            "email_credential_form": credential_form,
            "email_credential_test_form": test_form,
        },
    )
