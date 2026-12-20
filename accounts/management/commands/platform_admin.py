"""Manage dedicated Platform Admin accounts from an authorized shell."""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.management.operator_password import ask_operator_password
from accounts.models import PlatformAdminGrant


class Command(BaseCommand):
    help = "Provision a dedicated account pending MFA enrollment or revoke its Platform Admin grant."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("provision", "enroll", "revoke"))
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        users = get_user_model().objects
        email = users.normalize_email(options["email"])
        try:
            get_user_model()._meta.get_field("email").clean(email, None)
        except ValidationError as error:
            raise CommandError("Enter a valid operator email address.") from error

        if options["action"] == "provision":
            self.provision(users, email)
            self.stdout.write(self.style.SUCCESS("Platform Admin grant created. MFA enrollment is required for sign-in."))
        elif options["action"] == "enroll":
            if not settings.PLATFORM_MFA_PROTOTYPE:
                raise CommandError("The local WebAuthn prototype must be enabled to prepare enrollment.")
            self.stdout.write(self.enroll(users, email))
        else:
            self.revoke(users, email)
            self.stdout.write(self.style.SUCCESS("Platform Admin grant revoked."))

    @staticmethod
    def provision(users, email):
        try:
            with transaction.atomic():
                if users.filter(email__iexact=email).exists():
                    raise CommandError("Choose an unused email address for the dedicated account.")
                user = users.create_user(email=email, is_active=False)
                PlatformAdminGrant.objects.create(user=user)
        except IntegrityError as error:
            if users.filter(email__iexact=email).exists():
                raise CommandError("Choose an unused email address for the dedicated account.") from error
            raise

    @staticmethod
    def enroll(users, email):
        account = users.filter(
            email__iexact=email, is_active=False, platform_admin_grant__isnull=False,
            platform_admin_grant__revoked_at__isnull=True,
        ).first()
        if account is None:
            raise CommandError("Select a Platform Admin account pending enrollment.")
        password = ask_operator_password(account)
        code = secrets.token_urlsafe(32)
        digest = make_password(code)
        with transaction.atomic():
            user = users.select_for_update().filter(pk=account.pk, is_active=False, email__iexact=email).first()
            if user is None:
                raise CommandError("Select a Platform Admin account pending enrollment.")
            grant = PlatformAdminGrant.objects.select_for_update().filter(user=user, revoked_at__isnull=True).first()
            if grant is None:
                raise CommandError("Select a Platform Admin account pending enrollment.")
            user.set_password(password)
            user.save(update_fields=["password"])
            grant.enrollment_digest = digest
            grant.enrollment_expires_at = timezone.now() + timedelta(minutes=10)
            grant.challenge_id = None
            grant.save(update_fields=["enrollment_digest", "enrollment_expires_at", "challenge_id"])
        return code

    @staticmethod
    @transaction.atomic
    def revoke(users, email):
        user = users.select_for_update().filter(email__iexact=email).first()
        if user is None:
            raise CommandError("No Platform Admin grant exists for this account.")
        grant = PlatformAdminGrant.objects.select_for_update().filter(user=user).first()
        if grant is None:
            raise CommandError("No Platform Admin grant exists for this account.")
        if grant.revoked_at is None:
            grant.revoked_at = timezone.now()
            grant.enrollment_digest = ""
            grant.enrollment_expires_at = None
            grant.challenge_id = None
            grant.save(update_fields=["revoked_at", "enrollment_digest", "enrollment_expires_at", "challenge_id"])
        if user.is_active:
            user.is_active = False
            user.save(update_fields=["is_active"])
