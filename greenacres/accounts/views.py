from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.shortcuts import render
from django.urls import reverse_lazy
from django.views.generic import CreateView

from allauth.socialaccount.models import SocialAccount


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
    return render(
        request,
        "accounts/profile.html",
        {
            "google_account": google_account,
        },
    )
