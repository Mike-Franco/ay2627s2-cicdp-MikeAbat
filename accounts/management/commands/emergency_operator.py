"""Provision or recover a separate emergency operator on local PostgreSQL."""

import getpass
import warnings

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from inventory_access.models import BusinessMembership


class Command(BaseCommand):
    help = "Provision or recover a dedicated local emergency operator for /ops-admin/."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("provision", "recover"))
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        if (
            settings.DJANGO_ENV not in {"development", "test"}
            or settings.DATABASES["default"]["HOST"] not in {"localhost", "127.0.0.1", "::1"}
        ):
            raise CommandError("Emergency operator commands require development or test with loopback PostgreSQL.")

        user_model = get_user_model()
        email = user_model.objects.normalize_email(options["email"])
        try:
            user_model._meta.get_field("email").clean(email, None)
        except ValidationError as error:
            raise CommandError("Enter a valid operator email address.") from error

        if options["action"] == "provision":
            if user_model.objects.filter(email__iexact=email).exists():
                raise CommandError("This email already belongs to an account. Choose a separate operator email.")
            operator = user_model(email=email, is_active=True, is_staff=True, is_superuser=True)
            operator.set_password(self._password(operator))
            try:
                with transaction.atomic():
                    operator.save(force_insert=True)
            except IntegrityError as error:
                if user_model.objects.filter(email__iexact=email).exists():
                    raise CommandError("This email already belongs to an account.") from error
                raise
            self.stdout.write(self.style.SUCCESS("Emergency operator created with no tenant membership."))
            return

        operator = self._recoverable_operator(user_model.objects, email)
        password = self._password(operator)
        with transaction.atomic():
            operator = self._recoverable_operator(user_model.objects.select_for_update(), email)
            operator.set_password(password)
            operator.save(update_fields=["password"])
        self.stdout.write(self.style.SUCCESS("Emergency operator password replaced. Sign in again to verify recovery."))

    @staticmethod
    def _recoverable_operator(users, email):
        operator = users.filter(email__iexact=email, is_active=True, is_staff=True, is_superuser=True).first()
        if operator is None or BusinessMembership.objects.filter(user=operator).exists():
            raise CommandError("Recovery requires an active standalone emergency superuser with no tenant membership.")
        return operator

    @staticmethod
    def _password(operator):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("Emergency operator password: ")
                confirmation = getpass.getpass("Confirm password: ")
        except (getpass.GetPassWarning, EOFError, OSError, KeyboardInterrupt) as error:
            raise CommandError("Hidden password input is unavailable.") from error
        if password != confirmation:
            raise CommandError("Passwords do not match.")
        if not password:
            raise CommandError("Password cannot be blank.")
        try:
            validate_password(password, operator)
        except ValidationError as error:
            raise CommandError("Password does not meet the configured policy: " + " ".join(error.messages)) from error
        return password
