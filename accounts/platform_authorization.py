"""Check dedicated operator session proofs before granting platform access."""

from django.apps import apps
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.db import transaction
from django.db.transaction import TransactionManagementError
from django.utils import timezone

from .models import PlatformAdminGrant

VERIFIED = "tory_platform_verified"
VERIFIED_SECONDS = 300


def platform_requests_allowed(request):
    """Share the prototype's loopback boundary with all Platform Admin views."""
    return (
        settings.PLATFORM_MFA_PROTOTYPE
        and settings.DJANGO_ENV in {"development", "test"}
        and request.get_host().partition(":")[0] == "localhost"
        and request.META.get("REMOTE_ADDR") in {"127.0.0.1", "::1"}
        and not request.user.is_authenticated
        and SESSION_KEY not in request.session
    )


def proof_is_fresh(timestamp, seconds):
    return type(timestamp) in (int, float) and 0 <= timezone.now().timestamp() - timestamp < seconds


def current_platform_admin(request, *, for_update=False):
    """Return the live grant bound to a fresh WebAuthn proof, or deny access.

    Mutating callers must open a transaction. Locks follow the account,
    grant, authenticator order so a concurrent revocation cannot complete
    between authorization and the caller's write.
    """
    if not platform_requests_allowed(request) or not apps.is_installed("allauth.mfa"):
        return None

    proof = request.session.get(VERIFIED)
    if not isinstance(proof, dict) or not proof_is_fresh(proof.get("at"), VERIFIED_SECONDS):
        return None
    identifiers = ("user", "grant", "version", "key")
    if any(type(proof.get(field)) is not int or not 0 <= proof[field] <= 2**63 - 1 for field in identifiers):
        return None

    authenticator = apps.get_model("mfa", "Authenticator")
    if for_update:
        if not transaction.get_connection().in_atomic_block:
            raise TransactionManagementError("Platform Admin writes require an active transaction.")
        user = get_user_model().objects.select_for_update().filter(
            pk=proof["user"], is_active=True, is_staff=False, is_superuser=False,
            access_version=proof["version"],
        ).first()
        if user is None:
            return None
        grant = PlatformAdminGrant.objects.select_for_update().filter(
            pk=proof["grant"], user=user, revoked_at__isnull=True,
        ).first()
        if grant is None:
            return None
        if not authenticator.objects.select_for_update().filter(
            pk=proof["key"], user=user, type=authenticator.Type.WEBAUTHN,
        ).exists():
            return None
        if not proof_is_fresh(proof.get("at"), VERIFIED_SECONDS):
            return None
        grant.user = user
        return grant

    keys = authenticator.objects.filter(
        pk=proof["key"], user_id=proof["user"], type=authenticator.Type.WEBAUTHN,
    )
    return PlatformAdminGrant.objects.select_related("user").filter(
        pk=proof["grant"], revoked_at__isnull=True,
        user__is_active=True, user__is_staff=False, user__is_superuser=False,
        user__access_version=proof["version"], user_id__in=keys.values("user_id"),
    ).first()
