import json
from io import StringIO
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import PlatformAdminGrant


@skipUnless(settings.PLATFORM_MFA_PROTOTYPE, "The local WebAuthn prototype is opt-in.")
class PlatformMFATests(TestCase):
    email = "mfa-operator@example.test"
    password = "platform-operator-test-passphrase"

    def setUp(self):
        self.client = Client(HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
        call_command("platform_admin", "provision", email=self.email, stdout=StringIO())
        self.grant = PlatformAdminGrant.objects.select_related("user").get(user__email=self.email)

    def issue_enrollment(self):
        output = StringIO()
        with patch("accounts.management.commands.platform_admin.ask_operator_password", return_value=self.password):
            call_command("platform_admin", "enroll", email=self.email, stdout=output)
        return output.getvalue().strip()

    def begin_enrollment(self, code):
        return self.client.post(reverse("platform-admin-enroll"), {"email": self.email, "code": code})

    def begin_sign_in(self):
        return self.client.post(reverse("platform-admin-login"), {"email": self.email, "password": self.password})

    def assert_unverified(self):
        response = self.client.get(reverse("platform-admin-status"))
        self.assertRedirects(response, reverse("platform-admin-login"), fetch_redirect_response=False)

    def verify(self):
        return self.client.post(reverse("platform-admin-verify"), {"credential": json.dumps({"type": "public-key"})})

    def test_local_only_gate_and_csrf(self):
        url = reverse("platform-admin-login")
        self.assertEqual(Client(HTTP_HOST="localhost", REMOTE_ADDR="192.0.2.73").get(url).status_code, 404)
        self.assertEqual(Client(HTTP_HOST="127.0.0.1", REMOTE_ADDR="127.0.0.1").get(url).status_code, 404)
        secured = Client(HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1", enforce_csrf_checks=True)
        self.assertEqual(secured.post(url, {"email": self.email, "password": self.password}).status_code, 403)
        self.assert_unverified()

    def test_enrollment_code_is_single_use_and_failed_verification_requires_restart(self):
        code = self.issue_enrollment()
        self.assertEqual(self.begin_enrollment("incorrect").status_code, 400)
        self.assertEqual(self.begin_enrollment(code).status_code, 200)
        self.assert_unverified()
        self.assertEqual(self.verify().status_code, 400)
        self.assertEqual(self.begin_enrollment(code).status_code, 400)
        self.grant.user.refresh_from_db()
        self.assertFalse(self.grant.user.is_active)

    def test_enrollment_and_password_alone_cannot_authorize_a_platform_session(self):
        from allauth.mfa.models import Authenticator

        code = self.issue_enrollment()
        self.assertEqual(self.begin_enrollment(code).status_code, 200)
        with (
            patch("accounts.platform_mfa.webauthn.parse_registration_response"),
            patch("accounts.platform_mfa.webauthn.complete_registration"),
        ):
            self.assertEqual(self.verify().headers["Location"], reverse("platform-admin-login"))
        self.assert_unverified()
        key = Authenticator.objects.get(user=self.grant.user, type=Authenticator.Type.WEBAUTHN)
        with patch("accounts.platform_mfa.webauthn.begin_authentication", return_value={}):
            self.assertEqual(self.begin_sign_in().status_code, 200)
        self.assert_unverified()
        self.assertNotIn("_auth_user_id", self.client.session)

        with (
            patch("accounts.platform_mfa.webauthn.parse_authentication_response"),
            patch("accounts.platform_mfa.webauthn.complete_authentication", return_value=key),
        ):
            self.assertEqual(self.verify().headers["Location"], reverse("platform-admin-status"))
        response = self.client.get(reverse("platform-admin-status"))
        self.assertContains(response, "Platform Admin access verified")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(self.verify().status_code, 400)

        from accounts.platform_authorization import VERIFIED, VERIFIED_SECONDS

        session = self.client.session
        valid_proof = session[VERIFIED].copy()
        session[VERIFIED] = {**valid_proof, "at": valid_proof["at"] - VERIFIED_SECONDS}
        session.save()
        self.assert_unverified()

        session = self.client.session
        session[VERIFIED] = valid_proof
        session.save()
        call_command("platform_admin", "revoke", email=self.email, stdout=StringIO())
        self.assert_unverified()

    def test_password_authentication_excludes_tenant_and_emergency_identities(self):
        from django.contrib.auth import get_user_model

        from inventory_access.models import Business, BusinessMembership

        users = get_user_model().objects
        manager = users.create_user(email="mfa-tenant@example.test", password=self.password)
        BusinessMembership.objects.create(user=manager, role="manager", business=Business.objects.create(name="Shop"))
        emergency = users.create_superuser(email="mfa-emergency@example.test", password=self.password)
        for account in (manager, emergency):
            with self.subTest(account=account.email):
                response = self.client.post(reverse("platform-admin-login"), {
                    "email": account.email, "password": self.password,
                })
                self.assertEqual(response.status_code, 400)
                self.assert_unverified()
        self.client.force_login(manager)
        self.assertEqual(self.client.get(reverse("platform-admin-status")).status_code, 404)
