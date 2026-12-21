from datetime import timedelta
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.db.transaction import TransactionManagementError
from django.test import RequestFactory, TransactionTestCase
from django.utils import timezone

from accounts.models import PlatformAdminGrant
from accounts.platform_authorization import VERIFIED, VERIFIED_SECONDS, current_platform_admin


@skipUnless(settings.PLATFORM_MFA_PROTOTYPE, "The local WebAuthn prototype is opt-in.")
class PlatformAuthorizationTests(TransactionTestCase):
    def setUp(self):
        from allauth.mfa.models import Authenticator

        self.users = get_user_model().objects
        self.operator = self.users.create_user(email="platform-proof@example.test")
        self.grant = PlatformAdminGrant.objects.create(user=self.operator)
        self.key = Authenticator.objects.create(user=self.operator, type=Authenticator.Type.WEBAUTHN, data={})
        self.request = RequestFactory().get("/", HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
        self.request.user = AnonymousUser()
        self.request.session = {}
        self.proof = {
            "user": self.operator.pk,
            "grant": self.grant.pk,
            "key": self.key.pk,
            "version": self.operator.access_version,
            "at": timezone.now().timestamp(),
        }
        self.request.session[VERIFIED] = self.proof.copy()

    def test_current_factor_authorizes_read_and_locked_write(self):
        self.assertEqual(current_platform_admin(self.request), self.grant)
        with self.assertRaises(TransactionManagementError):
            current_platform_admin(self.request, for_update=True)
        with transaction.atomic():
            self.assertEqual(current_platform_admin(self.request, for_update=True), self.grant)

    def test_locked_write_denies_proof_that_expires_while_waiting_for_locks(self):
        before_wait = timezone.now()
        self.request.session[VERIFIED]["at"] = before_wait.timestamp()
        after_wait = before_wait + timedelta(seconds=VERIFIED_SECONDS)

        with patch("accounts.platform_authorization.timezone.now", side_effect=(before_wait, after_wait)):
            with transaction.atomic():
                self.assertIsNone(current_platform_admin(self.request, for_update=True))

    def test_invalid_proofs_are_denied(self):
        invalid = (
            {},
            {"at": False},
            {"at": self.proof["at"] + 1},
            {"at": self.proof["at"] - VERIFIED_SECONDS},
            {"version": self.proof["version"] + 1},
            {"user": 2**63},
            {"user": str(self.operator.pk)},
            {"grant": self.grant.pk + 1},
            {"key": self.key.pk + 1},
        )
        for changes in invalid:
            with self.subTest(changes=changes):
                self.request.session[VERIFIED] = {**self.proof, **changes} if changes else {}
                self.assertIsNone(current_platform_admin(self.request))
                with transaction.atomic():
                    self.assertIsNone(current_platform_admin(self.request, for_update=True))

    def test_operator_access_respects_request_boundary(self):
        user = self.users.create_user(email="ordinary-manager@example.test")
        self.request.user = user
        self.assertIsNone(current_platform_admin(self.request))
        self.request.user = AnonymousUser()
        self.request.session[SESSION_KEY] = str(user.pk)
        self.assertIsNone(current_platform_admin(self.request))
        del self.request.session[SESSION_KEY]
        self.request.META["REMOTE_ADDR"] = "192.0.2.1"
        self.assertIsNone(current_platform_admin(self.request))

    def test_factor_removal_and_grant_revocation_end_access(self):
        from allauth.mfa.models import Authenticator

        Authenticator.objects.filter(pk=self.key.pk).update(type=Authenticator.Type.TOTP)
        self.assertIsNone(current_platform_admin(self.request))

        Authenticator.objects.filter(pk=self.key.pk).update(type=Authenticator.Type.WEBAUTHN)
        PlatformAdminGrant.objects.filter(pk=self.grant.pk).update(revoked_at=timezone.now())
        self.assertIsNone(current_platform_admin(self.request))
        with transaction.atomic():
            self.assertIsNone(current_platform_admin(self.request, for_update=True))
