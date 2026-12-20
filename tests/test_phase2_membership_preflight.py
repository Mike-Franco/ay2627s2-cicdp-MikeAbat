from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, transaction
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

    def test_database_rejects_an_inactive_membership_in_a_second_business(self):
        other = Business.objects.create(name="Other")
        with self.assertRaises(IntegrityError), transaction.atomic():
            BusinessMembership.objects.create(
                business=other, user=self.user, role=BusinessMembership.Role.STAFF, is_active=False,
            )
        self.assertEqual(BusinessMembership.objects.filter(user=self.user).count(), 1)

    def test_database_rejects_unsupported_roles_and_privileged_members(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            BusinessMembership.objects.filter(pk=self.membership.pk).update(role="legacy")
        with self.assertRaises(IntegrityError), transaction.atomic():
            get_user_model().objects.filter(pk=self.user.pk).update(is_superuser=True)
        operator = get_user_model().objects.create_superuser(email="ops@example.test")
        with self.assertRaises(IntegrityError), transaction.atomic():
            BusinessMembership.objects.create(
                user=operator, business=self.business, role=BusinessMembership.Role.MANAGER,
            )
        self.assertEqual(BusinessMembership.objects.get(pk=self.membership.pk).role, "manager")
