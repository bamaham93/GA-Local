from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.urls import reverse

from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialAccount


GOOGLE_PROVIDER = "google"


class CrossCutGoogleWorkspaceSocialAccountAdapter(DefaultSocialAccountAdapter):
    """Keep Google as identity proof while CrossCut owns authorization."""

    def pre_social_login(self, request, sociallogin) -> None:
        super().pre_social_login(request, sociallogin)

        if sociallogin.account.provider != GOOGLE_PROVIDER:
            return

        self._validate_google_workspace_identity(sociallogin)
        self._prevent_second_google_link_for_current_user(request, sociallogin)

        if sociallogin.is_existing:
            return

        matched_user = self._get_verified_email_match(sociallogin)
        if matched_user is None:
            return

        try:
            with transaction.atomic():
                sociallogin.connect(request, matched_user)
        except IntegrityError as exc:
            raise PermissionDenied(
                "This Google account is already linked to a CrossCut user."
            ) from exc

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        email = self._identity_value(sociallogin, "email")
        if email:
            user.email = email.lower()
        return user

    def save_user(self, request, sociallogin, form=None):
        user = super().save_user(request, sociallogin, form=form)
        elevated_fields = []
        if user.is_staff:
            user.is_staff = False
            elevated_fields.append("is_staff")
        if user.is_superuser:
            user.is_superuser = False
            elevated_fields.append("is_superuser")
        if elevated_fields:
            user.save(update_fields=elevated_fields)
        return user

    def get_connect_redirect_url(self, request, socialaccount) -> str:
        return reverse("account_profile")

    def _validate_google_workspace_identity(self, sociallogin) -> None:
        sub = self._identity_value(sociallogin, "sub")
        hd = self._identity_value(sociallogin, "hd")
        email_verified = bool(
            sociallogin.account.extra_data.get("email_verified")
            or sociallogin.account.extra_data.get("verified_email")
        )
        allowed_domains = {
            domain.lower()
            for domain in getattr(settings, "GOOGLE_WORKSPACE_ALLOWED_DOMAINS", [])
        }

        if not sub:
            raise PermissionDenied("Google did not return a stable OIDC subject.")
        if sociallogin.account.uid != sub:
            raise PermissionDenied("Google identity subject did not match account UID.")
        if not email_verified:
            raise PermissionDenied("Google did not verify this account email address.")
        if not allowed_domains:
            raise PermissionDenied("No Google Workspace domains are configured.")
        if not hd or hd.lower() not in allowed_domains:
            raise PermissionDenied(
                "This Google account is not in the approved Green Acres Workspace."
            )

    def _prevent_second_google_link_for_current_user(self, request, sociallogin) -> None:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return
        if sociallogin.state.get("process") != "connect":
            return

        existing_other_link = SocialAccount.objects.filter(
            user=user,
            provider=GOOGLE_PROVIDER,
        ).exclude(uid=sociallogin.account.uid)
        if existing_other_link.exists():
            raise PermissionDenied(
                "This CrossCut account is already linked to another Google account."
            )

    def _get_verified_email_match(self, sociallogin):
        email = self._identity_value(sociallogin, "email")
        if not email:
            return None

        User = get_user_model()
        matches = list(
            User._default_manager.filter(
                email__iexact=email,
            ).order_by("pk")
        )

        if not matches:
            return None
        if len(matches) > 1:
            raise PermissionDenied(
                "Multiple CrossCut accounts use this verified Google email address."
            )

        user = matches[0]
        if not user.is_active:
            raise PermissionDenied("The matching CrossCut user is inactive.")

        existing_other_link = SocialAccount.objects.filter(
            user=user,
            provider=GOOGLE_PROVIDER,
        ).exclude(uid=sociallogin.account.uid)
        if existing_other_link.exists():
            raise PermissionDenied(
                "The matching CrossCut user is already linked to another Google account."
            )

        return user

    @staticmethod
    def _identity_value(sociallogin, key: str) -> str:
        value = sociallogin.account.extra_data.get(key, "")
        return str(value).strip()
