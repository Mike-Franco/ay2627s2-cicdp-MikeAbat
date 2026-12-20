"""Report CA1 membership conflicts before enforcing the Phase 2 constraints."""

from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS
from django.db.models import Count, Q

from inventory_access.models import BusinessMembership


class Command(BaseCommand):
    help = "Read-only check for legacy records that conflict with Phase 2 membership rules."

    def add_arguments(self, parser):
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS)

    def handle(self, *args, **options):
        memberships = BusinessMembership.objects.using(options["database"])
        multiple_businesses = (
            memberships.values("user_id").annotate(total=Count("business_id", distinct=True))
            .filter(total__gt=1).order_by().count()
        )
        unsupported_roles = memberships.exclude(role__in=BusinessMembership.Role.values).count()
        privileged_users = (
            memberships.filter(Q(user__is_staff=True) | Q(user__is_superuser=True))
            .order_by().values("user_id").distinct().count()
        )
        self.stdout.write(f"Users with memberships in multiple businesses: {multiple_businesses}")
        self.stdout.write(f"Memberships with unsupported roles: {unsupported_roles}")
        self.stdout.write(f"Django staff or superusers with tenant memberships: {privileged_users}")
        if multiple_businesses or unsupported_roles or privileged_users:
            raise CommandError("Phase 2 membership conflicts found. Review with the owner before migration.")
        self.stdout.write(self.style.SUCCESS("No Phase 2 membership conflicts found."))
