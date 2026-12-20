from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import PlatformAdminGrant
from accounts.password_resets import request_password_reset
from inventory_access.models import Business, BusinessMembership


class PlatformAdminGrantTests(TestCase):
    email = "operator@example.test"
    password = "operator-test-only-passphrase"

    def command(self, action, email=None):
        call_command("platform_admin", action, email=email or self.email, stdout=StringIO())

    def test_provision_prepares_an_isolated_identity_without_a_password(self):
        self.command("provision", self.email.upper())
        grant = PlatformAdminGrant.objects.select_related("user").get()
        account = grant.user
        self.assertEqual(account.email, self.email)
        self.assertFalse(account.is_active)
        self.assertFalse(account.has_usable_password())
        self.assertFalse(account.is_staff)
        self.assertFalse(account.is_superuser)
        self.assertFalse(account.business_memberships.exists())
        self.assertIsNone(grant.revoked_at)
        self.assertIsNone(request_password_reset(self.email, "192.0.2.45").credentials)

    def test_admin_can_only_provision_an_unused_email(self):
        user_model = get_user_model()
        business = Business.objects.create(name="Tenant")
        tenant = user_model.objects.create_user(email="manager@example.test", password=self.password)
        BusinessMembership.objects.create(user=tenant, business=business, role="manager")
        emergency = user_model.objects.create_superuser(email="emergency@example.test", password=self.password)
        for user in (tenant, emergency):
            with self.subTest(email=user.email):
                with self.assertRaisesMessage(CommandError, "Choose an unused email address"):
                    self.command("provision", user.email.upper())
                with self.assertRaisesMessage(CommandError, "No Platform Admin grant"):
                    self.command("revoke", user.email)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    PlatformAdminGrant.objects.create(user=user)
                user.refresh_from_db()
                self.assertTrue(user.is_active)
                self.assertTrue(user.check_password(self.password))
        self.assertFalse(PlatformAdminGrant.objects.exists())

    def test_grant_account_cannot_obtain_django_privileges_or_membership(self):
        self.command("provision")
        account = PlatformAdminGrant.objects.get().user
        business = Business.objects.create(name="Tenant")
        with self.assertRaises(IntegrityError), transaction.atomic():
            BusinessMembership.objects.create(user=account, business=business, role="staff")
        with self.assertRaises(IntegrityError), transaction.atomic():
            get_user_model().objects.filter(pk=account.pk).update(is_staff=True, is_superuser=True)
        other = get_user_model().objects.create_user(email="another@example.test")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlatformAdminGrant.objects.filter(user=account).update(user=other)

    def test_platform_operator_cannot_use_the_tenant_or_emergency_login(self):
        self.command("provision")
        account = PlatformAdminGrant.objects.get().user
        # Model a future enrolled account. Tenant and ops-admin login still deny it.
        account.set_password(self.password)
        account.is_active = True
        account.save(update_fields=["password", "is_active"])
        self.assertIsNone(request_password_reset(self.email, "192.0.2.46").credentials)
        for endpoint in ("login", "admin:login"):
            with self.subTest(endpoint=endpoint):
                response = self.client.post(reverse(endpoint), {
                    "email": self.email, "username": self.email, "password": self.password,
                })
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_revoke_deactivates_and_retains_the_grant(self):
        self.command("provision")
        account = PlatformAdminGrant.objects.get().user
        account.is_active = True
        account.save(update_fields=["is_active"])
        account.refresh_from_db()
        epoch_before_revocation = account.access_version
        self.command("revoke")
        account.refresh_from_db()
        grant = PlatformAdminGrant.objects.get(user=account)
        self.assertFalse(account.is_active)
        self.assertGreater(account.access_version, epoch_before_revocation)
        self.assertIsNotNone(grant.revoked_at)
        previous = grant.revoked_at
        self.command("revoke")
        grant.refresh_from_db()
        self.assertEqual(grant.revoked_at, previous)
