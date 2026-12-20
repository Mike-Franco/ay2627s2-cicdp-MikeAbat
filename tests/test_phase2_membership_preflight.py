from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from inventory_access.models import Business, BusinessMembership


class Phase2MembershipPreflightTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(email="manager@example.test")
        self.business = Business.objects.create(name="Example")
        self.membership = BusinessMembership.objects.create(
            business=self.business, user=self.user, role=BusinessMembership.Role.MANAGER,
        )
        self.output = StringIO()

    def run_preflight(self):
        call_command("check_phase2_memberships", stdout=self.output)

    def test_single_supported_membership_passes(self):
        self.run_preflight()
        self.assertIn("No Phase 2 membership conflicts found.", self.output.getvalue())

    def test_inactive_membership_in_second_business_counts(self):
        BusinessMembership.objects.create(
            business=Business.objects.create(name="Other"), user=self.user,
            role=BusinessMembership.Role.STAFF, is_active=False,
        )
        with self.assertRaises(CommandError):
            self.run_preflight()
        self.assertIn("multiple businesses: 1", self.output.getvalue())
        self.assertEqual(BusinessMembership.objects.filter(user=self.user).count(), 2)

    def test_unsupported_role_and_privileged_membership_are_reported(self):
        BusinessMembership.objects.filter(pk=self.membership.pk).update(role="legacy")
        get_user_model().objects.filter(pk=self.user.pk).update(is_superuser=True)
        with self.assertRaises(CommandError):
            self.run_preflight()
        self.assertIn("unsupported roles: 1", self.output.getvalue())
        self.assertIn("superusers with tenant memberships: 1", self.output.getvalue())
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.role, "legacy")
