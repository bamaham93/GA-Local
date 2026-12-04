from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialLogin
from cryptography.fernet import Fernet
from rest_framework import status
from rest_framework.test import APIClient

from inventory.models import NotificationDelivery, Shed

from .adapters import CrossCutGoogleWorkspaceSocialAccountAdapter
from .admin import UserEmailCredentialAdminForm
from .models import UserEmailCredential, UserEmailCredentialSettings
from .services import resolve_operational_smtp_sender


GOOGLE_TEST_PROVIDER_SETTINGS = {
    "google": {
        "APP": {
            "client_id": "test-client-id",
            "secret": "test-client-secret",
            "key": "",
        },
        "SCOPE": ["openid", "email", "profile"],
        "OAUTH_PKCE_ENABLED": True,
    }
}
CREDENTIAL_TEST_KEY = "_V-oWUaqFi7Mhm2vNA5fWTyEI21Ni9FlMx7YKvz1R-0="


class LoginRequiredByDefaultTests(TestCase):
    def test_login_page_stays_public(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Sign in with Google")

    def test_home_requires_login(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.assertIn("next=/", response["Location"])

    def test_signup_requires_login(self):
        response = self.client.get(reverse("signup"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_authenticated_user_can_reach_home(self):
        user = get_user_model().objects.create_user(username="user", password="pass")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)

    @override_settings(SOCIALACCOUNT_PROVIDERS=GOOGLE_TEST_PROVIDER_SETTINGS)
    def test_google_callback_stays_public(self):
        response = self.client.get(reverse("google_callback"))

        self.assertNotEqual(response.status_code, 302)
        self.assertNotIn("/accounts/login/", response.get("Location", ""))

    def test_account_profile_requires_login(self):
        response = self.client.get(reverse("account_profile"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_account_profile_shows_google_link_state(self):
        user = get_user_model().objects.create_user(
            username="profile-user",
            password="pass",
            email="profile@greenacres.info",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("account_profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Google account linked")
        self.assertContains(response, "No")

        SocialAccount.objects.create(
            user=user,
            provider="google",
            uid="google-profile-sub",
            extra_data={
                "sub": "google-profile-sub",
                "email": "profile@greenacres.info",
                "email_verified": True,
                "hd": "greenacres.info",
            },
        )

        response = self.client.get(reverse("account_profile"))

        self.assertContains(response, "Yes")
        self.assertContains(response, "profile@greenacres.info")


@override_settings(
    CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=CREDENTIAL_TEST_KEY,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class UserEmailCredentialTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="smtp-user",
            email="smtp-user@greenacres.info",
            password="pass",
        )
        self.client.force_login(self.user)

    def test_user_can_save_own_smtp_credential_encrypted(self):
        response = self.client.post(
            reverse("account_profile"),
            {
                "action": "save_email_credential",
                "sender_email": "smtp-user@greenacres.info",
                "app_password": "google-app-password",
                "is_enabled": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        credential = UserEmailCredential.objects.get(user=self.user)
        self.assertEqual(credential.sender_email, "smtp-user@greenacres.info")
        self.assertTrue(credential.is_enabled)
        self.assertNotIn("google-app-password", credential.encrypted_app_password)
        self.assertEqual(credential.get_app_password(), "google-app-password")
        self.assertNotContains(response, "google-app-password")

    def test_admin_form_stores_write_only_app_password(self):
        form = UserEmailCredentialAdminForm(
            data={
                "user": self.user.pk,
                "sender_email": "smtp-user@greenacres.info",
                "app_password": "admin app password",
                "is_enabled": "on",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        credential = form.save()

        self.assertEqual(credential.sender_email, "smtp-user@greenacres.info")
        self.assertTrue(credential.has_app_password)
        self.assertNotEqual(credential.encrypted_app_password, "admin app password")
        self.assertEqual(credential.get_app_password(), "adminapppassword")

    def test_user_can_replace_sender_without_reentering_password(self):
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="old@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("old-app-password")
        credential.save()

        response = self.client.post(
            reverse("account_profile"),
            {
                "action": "save_email_credential",
                "sender_email": "new@greenacres.info",
                "app_password": "",
                "is_enabled": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        credential.refresh_from_db()
        self.assertEqual(credential.sender_email, "new@greenacres.info")
        self.assertEqual(credential.get_app_password(), "old-app-password")

    def test_missing_encryption_key_blocks_credential_save(self):
        with override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=""):
            response = self.client.post(
                reverse("account_profile"),
                {
                    "action": "save_email_credential",
                    "sender_email": "smtp-user@greenacres.info",
                    "app_password": "google-app-password",
                    "is_enabled": "on",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(UserEmailCredential.objects.filter(user=self.user).exists())
        self.assertContains(response, "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY")

    def test_encrypted_value_is_decryptable_with_configured_key(self):
        credential = UserEmailCredential(
            user=self.user,
            sender_email="smtp-user@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("google-app-password")

        decrypted = Fernet(CREDENTIAL_TEST_KEY.encode("utf-8")).decrypt(
            credential.encrypted_app_password.encode("utf-8")
        )

        self.assertEqual(decrypted.decode("utf-8"), "google-app-password")

    def test_email_credential_settings_store_global_smtp_user(self):
        fallback_user = get_user_model().objects.create_user(
            username="global-smtp",
            email="global-smtp@greenacres.info",
            password="pass",
        )

        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = fallback_user
        settings_obj.save()

        reloaded = UserEmailCredentialSettings.load()
        self.assertEqual(reloaded.global_smtp_user, fallback_user)

    def test_operational_sender_prefers_actor_smtp_app_password_before_global_fallback(
        self,
    ):
        actor_credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="actor@greenacres.info",
            is_enabled=True,
        )
        actor_credential.set_app_password("actor-app-password")
        actor_credential.save()
        fallback_user = get_user_model().objects.create_user(
            username="global-smtp",
            email="global-smtp@greenacres.info",
            password="pass",
        )
        global_credential = UserEmailCredential.objects.create(
            user=fallback_user,
            sender_email="global-smtp@greenacres.info",
            is_enabled=True,
        )
        global_credential.set_app_password("global-app-password")
        global_credential.save()
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = fallback_user
        settings_obj.save()

        smtp_sender = resolve_operational_smtp_sender(self.user)

        self.assertTrue(smtp_sender["configured"])
        self.assertEqual(smtp_sender["sender_source"], "user")
        self.assertEqual(smtp_sender["smtp_username"], "actor@greenacres.info")
        self.assertEqual(smtp_sender["smtp_password"], "actor-app-password")

    def test_operational_sender_uses_global_smtp_app_password_when_actor_missing(self):
        fallback_user = get_user_model().objects.create_user(
            username="global-smtp",
            email="global-smtp@greenacres.info",
            password="pass",
        )
        global_credential = UserEmailCredential.objects.create(
            user=fallback_user,
            sender_email="global-smtp@greenacres.info",
            is_enabled=True,
        )
        global_credential.set_app_password("global-app-password")
        global_credential.save()
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = fallback_user
        settings_obj.save()

        smtp_sender = resolve_operational_smtp_sender(self.user)

        self.assertTrue(smtp_sender["configured"])
        self.assertEqual(smtp_sender["sender_source"], "global")
        self.assertEqual(smtp_sender["smtp_username"], "global-smtp@greenacres.info")
        self.assertEqual(smtp_sender["smtp_password"], "global-app-password")

    def test_operational_sender_uses_global_source_for_fallback_user(self):
        global_credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="jacob@greenacres.info",
            is_enabled=True,
        )
        global_credential.set_app_password("jacob-app-password")
        global_credential.save()
        settings_obj = UserEmailCredentialSettings.load()
        settings_obj.global_smtp_user = self.user
        settings_obj.save()

        smtp_sender = resolve_operational_smtp_sender(self.user)

        self.assertTrue(smtp_sender["configured"])
        self.assertEqual(smtp_sender["sender_source"], "global")
        self.assertEqual(smtp_sender["smtp_username"], "jacob@greenacres.info")
        self.assertEqual(smtp_sender["smtp_password"], "jacob-app-password")

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_user_can_send_own_smtp_credential_test(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="smtp-user@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("google-app-password")
        credential.save()
        connection = mock_get_connection.return_value

        response = self.client.post(
            reverse("account_profile"),
            {
                "action": "test_email_credential",
                "recipient": "monitor@greenacres.info",
                "body": "Edited own credential test body.",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_called_once_with(
            username="smtp-user@greenacres.info",
            password="google-app-password",
            fail_silently=False,
        )
        self.assertEqual(mock_send_mail.call_args.kwargs["connection"], connection)
        self.assertEqual(
            mock_send_mail.call_args.args[1], "Edited own credential test body."
        )
        credential.refresh_from_db()
        self.assertIsNotNone(credential.last_success_at)
        self.assertEqual(credential.last_error, "")

    @patch("inventory.services.operational_email.get_connection")
    @patch("inventory.services.operational_email.send_mail")
    def test_user_can_send_sold_shed_workflow_test_without_selling_shed(
        self, mock_send_mail, mock_get_connection
    ):
        mock_send_mail.return_value = 1
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="smtp-user@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("google-app-password")
        credential.save()
        connection = mock_get_connection.return_value

        response = self.client.post(
            reverse("account_profile"),
            {
                "action": "test_sold_shed_email_credential",
                "recipient": "monitor@greenacres.info, jacob@greenacres.info",
                "body": "This body is ignored for the sold-shed workflow test.",
            },
        )

        self.assertEqual(response.status_code, 200)
        mock_get_connection.assert_any_call(
            username="smtp-user@greenacres.info",
            password="google-app-password",
            fail_silently=False,
        )
        mock_get_connection.assert_called_once_with(
            username="smtp-user@greenacres.info",
            password="google-app-password",
            fail_silently=False,
        )
        mock_send_mail.assert_called_once()
        self.assertEqual(
            mock_send_mail.call_args.args[3],
            ["jacob@greenacres.info", "monitor@greenacres.info"],
        )
        sent_subject = mock_send_mail.call_args.args[0]
        sent_body = mock_send_mail.call_args.args[1]
        self.assertIn("TEST-SOLD", sent_subject)
        self.assertIn("TEST EMAIL - do not update", sent_body)
        self.assertIn("We've sold shed TEST-SOLD", sent_body)
        self.assertIn("Customer Code: TEST", sent_body)
        self.assertIs(mock_send_mail.call_args.kwargs["connection"], connection)
        self.assertFalse(Shed.objects.filter(serial="TEST-SOLD").exists())
        self.assertContains(
            response,
            (
                "SMTP server accepted the sold-shed workflow test email to "
                "jacob@greenacres.info, monitor@greenacres.info."
            ),
        )

    def test_non_staff_profile_does_not_show_ntfy_test_button(self):
        response = self.client.get(reverse("account_profile"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Send NTFY Test")

    @patch("accounts.views.send_sold_shed_ntfy_test")
    def test_staff_profile_can_send_ntfy_test(self, send_ntfy_test):
        staff_user = get_user_model().objects.create_user(
            username="staff-profile",
            password="pass",
            is_staff=True,
        )
        self.client.force_login(staff_user)
        send_ntfy_test.return_value = NotificationDelivery(
            event_type=NotificationDelivery.EventType.SHED_SOLD,
            channel=NotificationDelivery.Channel.NTFY,
            status=NotificationDelivery.Status.SENT,
            target="crosscut_shed_notify",
        )

        response = self.client.post(
            reverse("account_profile"),
            {"action": "test_sold_shed_ntfy"},
        )

        self.assertEqual(response.status_code, 200)
        send_ntfy_test.assert_called_once_with()
        self.assertContains(
            response,
            "TEST ntfy notification sent to crosscut_shed_notify.",
        )

    def test_smtp_credential_test_handles_missing_encryption_key(self):
        credential = UserEmailCredential.objects.create(
            user=self.user,
            sender_email="smtp-user@greenacres.info",
            is_enabled=True,
        )
        credential.set_app_password("google-app-password")
        credential.save()

        with override_settings(CROSSCUT_CREDENTIAL_ENCRYPTION_KEY=""):
            response = self.client.post(
                reverse("account_profile"),
                {
                    "action": "test_email_credential",
                    "recipient": "monitor@greenacres.info",
                    "body": "Credential test body.",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CROSSCUT_CREDENTIAL_ENCRYPTION_KEY")
        credential.refresh_from_db()
        self.assertIsNotNone(credential.last_failure_at)
        self.assertIn("CROSSCUT_CREDENTIAL_ENCRYPTION_KEY", credential.last_error)


class APIDefaultAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_api_list_requires_authentication(self):
        response = self.client.get("/api/truckloads/")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_api_token_endpoint_stays_public(self):
        response = self.client.get("/api/auth/token/")

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


@override_settings(
    GOOGLE_WORKSPACE_ALLOWED_DOMAINS=["greenacres.info"],
    SOCIALACCOUNT_PROVIDERS=GOOGLE_TEST_PROVIDER_SETTINGS,
)
class GoogleWorkspaceSSOAdapterTests(TestCase):
    def setUp(self):
        self.adapter = CrossCutGoogleWorkspaceSocialAccountAdapter()
        self.factory = RequestFactory()
        self.User = get_user_model()

    def test_rejects_google_account_outside_allowed_workspace(self):
        request = self._request()
        sociallogin = self._sociallogin(
            sub="external-sub",
            email="external@example.com",
            hd="example.com",
        )

        with self.assertRaisesMessage(PermissionDenied, "approved Green Acres"):
            self.adapter.pre_social_login(request, sociallogin)

        self.assertFalse(SocialAccount.objects.exists())

    def test_rejects_google_identity_without_stable_sub(self):
        request = self._request()
        sociallogin = self._sociallogin(
            sub="",
            email="employee@greenacres.info",
            hd="greenacres.info",
        )

        with self.assertRaisesMessage(PermissionDenied, "stable OIDC subject"):
            self.adapter.pre_social_login(request, sociallogin)

    def test_links_existing_user_by_verified_workspace_email(self):
        user = self.User.objects.create_user(
            username="jane",
            email="jane@greenacres.info",
            password="pass",
        )
        request = self._request()
        sociallogin = self._sociallogin(
            sub="google-jane-sub",
            email="jane@greenacres.info",
            hd="greenacres.info",
        )

        self.adapter.pre_social_login(request, sociallogin)

        account = SocialAccount.objects.get(provider="google", uid="google-jane-sub")
        self.assertEqual(account.user, user)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_duplicate_email_match_is_denied_instead_of_guessed(self):
        for username in ["jane-1", "jane-2"]:
            self.User.objects.create_user(
                username=username,
                email="jane@greenacres.info",
                password="pass",
            )
        request = self._request()
        sociallogin = self._sociallogin(
            sub="ambiguous-sub",
            email="jane@greenacres.info",
            hd="greenacres.info",
        )

        with self.assertRaisesMessage(PermissionDenied, "Multiple CrossCut accounts"):
            self.adapter.pre_social_login(request, sociallogin)

        self.assertFalse(SocialAccount.objects.exists())

    def test_inactive_email_match_is_denied_instead_of_duplicated(self):
        self.User.objects.create_user(
            username="inactive-jane",
            email="jane@greenacres.info",
            password="pass",
            is_active=False,
        )
        request = self._request()
        sociallogin = self._sociallogin(
            sub="inactive-match-sub",
            email="jane@greenacres.info",
            hd="greenacres.info",
        )

        with self.assertRaisesMessage(PermissionDenied, "inactive"):
            self.adapter.pre_social_login(request, sociallogin)

        self.assertFalse(SocialAccount.objects.exists())

    def test_name_match_alone_does_not_link_account(self):
        self.User.objects.create_user(
            username="existing-pat",
            email="pat.other@greenacres.info",
            password="pass",
            first_name="Pat",
            last_name="Smith",
        )
        request = self._request()
        sociallogin = self._sociallogin(
            sub="pat-google-sub",
            email="pat.smith@greenacres.info",
            hd="greenacres.info",
            first_name="Pat",
            last_name="Smith",
        )

        self.adapter.pre_social_login(request, sociallogin)

        self.assertFalse(SocialAccount.objects.exists())

    def test_new_google_user_is_saved_with_minimal_permissions(self):
        request = self._request()
        sociallogin = self._sociallogin(
            sub="new-employee-sub",
            email="new.employee@greenacres.info",
            hd="greenacres.info",
            username="new-employee",
        )

        self.adapter.pre_social_login(request, sociallogin)
        user = self.adapter.save_user(request, sociallogin)

        self.assertEqual(user.email, "new.employee@greenacres.info")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.groups.count(), 0)

        account = SocialAccount.objects.get(provider="google", uid="new-employee-sub")
        self.assertEqual(account.user, user)

    def test_same_google_sub_cannot_link_to_multiple_users(self):
        user = self.User.objects.create_user(username="one")
        other = self.User.objects.create_user(username="two")
        SocialAccount.objects.create(user=user, provider="google", uid="same-sub")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SocialAccount.objects.create(
                    user=other,
                    provider="google",
                    uid="same-sub",
                )

    def test_connect_flow_rejects_second_google_identity_for_same_user(self):
        user = self.User.objects.create_user(
            username="linked",
            email="linked@greenacres.info",
        )
        SocialAccount.objects.create(
            user=user,
            provider="google",
            uid="existing-google-sub",
        )
        request = self._request(user=user)
        sociallogin = self._sociallogin(
            sub="new-google-sub",
            email="linked@greenacres.info",
            hd="greenacres.info",
        )
        sociallogin.state["process"] = "connect"

        with self.assertRaisesMessage(PermissionDenied, "already linked"):
            self.adapter.pre_social_login(request, sociallogin)

    def _request(self, user=None):
        request = self.factory.get("/")
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request.user = user if user is not None else AnonymousUser()
        return request

    def _sociallogin(
        self,
        *,
        sub: str,
        email: str,
        hd: str,
        username: str = "",
        first_name: str = "Green",
        last_name: str = "Acres",
        email_verified: bool = True,
    ) -> SocialLogin:
        extra_data = {
            "sub": sub,
            "email": email,
            "email_verified": email_verified,
            "hd": hd,
            "given_name": first_name,
            "family_name": last_name,
        }
        user = self.User(
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
        )
        account = SocialAccount(
            provider="google",
            uid=sub,
            extra_data=extra_data,
        )
        email_address = EmailAddress(
            email=email,
            verified=email_verified,
            primary=True,
        )
        return SocialLogin(
            user=user,
            account=account,
            email_addresses=[email_address],
        )
