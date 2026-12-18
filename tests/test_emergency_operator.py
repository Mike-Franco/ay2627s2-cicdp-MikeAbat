from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from inventory_access.authorization import authorized_inventories
from inventory_access.models import Business, BusinessMembership


@override_settings(DJANGO_ENV="test")
class EmergencyOperatorTests(TestCase):
    email = "emergency@example.test"
    initial = "original-local-recovery-passphrase"
    replacement = "different-local-recovery-passphrase"

    def run_command(self, action, password, *, email=None):
        # Model a local invocation for the command guard only. ORM queries still
        # use the real test database, including Compose's db service.
        local_settings = SimpleNamespace(DJANGO_ENV="test", DATABASES={"default": {"HOST": "127.0.0.1"}})
        with (
            patch("accounts.management.commands.emergency_operator.settings", local_settings),
            patch("accounts.management.commands.emergency_operator.getpass.getpass", side_effect=[password] * 2),
        ):
            call_command("emergency_operator", action, email=email or self.email)

    def test_provisions_standalone_operator_with_ops_login_and_no_inventory(self):
        self.run_command("provision", self.initial, email=self.email.upper())
        user = get_user_model().objects.get(email=self.email)
        self.assertTrue(user.is_active and user.is_staff and user.is_superuser)
        self.assertFalse(user.business_memberships.exists())
        self.assertFalse(authorized_inventories(user).exists())
        login, index = reverse("admin:login"), reverse("admin:index")
        response = self.client.post(login, {"username": self.email, "password": self.initial, "next": index})
        self.assertRedirects(response, index)

    def test_recovery_replaces_password_and_revokes_existing_admin_session(self):
        self.run_command("provision", self.initial)
        operator = get_user_model().objects.get(email=self.email)
        self.client.force_login(operator)
        self.run_command("recover", self.replacement)
        operator.refresh_from_db()
        self.assertFalse(operator.check_password(self.initial))
        self.assertTrue(operator.check_password(self.replacement))
        login, index = reverse("admin:login"), reverse("admin:index")
        self.assertRedirects(self.client.get(index), f"{login}?next={index}")
        login_client = Client()
        response = login_client.post(login, {"username": self.email, "password": self.replacement, "next": index})
        self.assertRedirects(response, index)

    def test_existing_privileged_manager_is_protected_even_with_inactive_membership(self):
        manager = get_user_model().objects.create_superuser(email=self.email, password=self.initial)
        membership = BusinessMembership.objects.create(
            user=manager, business=Business.objects.create(name="Existing workspace"),
            role=BusinessMembership.Role.MANAGER, is_active=False,
        )
        for action in ("provision", "recover"):
            with self.subTest(action=action), self.assertRaises(CommandError):
                self.run_command(action, self.replacement, email=self.email.upper())
        manager.refresh_from_db()
        self.assertTrue(manager.check_password(self.initial))
        self.assertTrue(manager.is_superuser)
        self.assertTrue(BusinessMembership.objects.filter(pk=membership.pk, user=manager).exists())

    @override_settings(DJANGO_ENV="production")
    def test_production_rejects_before_password_prompt(self):
        with patch("accounts.management.commands.emergency_operator.getpass.getpass") as prompt:
            with self.assertRaisesMessage(CommandError, "development or test"):
                call_command("emergency_operator", "provision", email=self.email)
        prompt.assert_not_called()
        self.assertFalse(get_user_model().objects.filter(email=self.email).exists())

    def test_nonlocal_database_rejects_before_password_prompt(self):
        with (
            patch.dict(settings.DATABASES["default"], {"HOST": "db.example.test"}),
            patch("accounts.management.commands.emergency_operator.getpass.getpass") as prompt,
            self.assertRaisesMessage(CommandError, "loopback PostgreSQL"),
        ):
            call_command("emergency_operator", "provision", email=self.email)
        prompt.assert_not_called()

    def test_short_password_is_rejected_without_creating_account(self):
        with self.assertRaisesMessage(CommandError, "configured policy"):
            self.run_command("provision", "too-short")
        self.assertFalse(get_user_model().objects.filter(email=self.email).exists())
