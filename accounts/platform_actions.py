"""Audited transitions for business and ordinary Manager access."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from inventory_access.models import Business, BusinessMembership

from .models import PlatformStatusEvent
from .platform_authorization import current_platform_admin


MAX_RECORD_ID = 2**63 - 1
REASON_LIMIT = PlatformStatusEvent._meta.get_field("reason").max_length


class UnknownStatusTarget(Exception):
    """The target does not exist or is outside Platform Admin authority."""


class StaleStatusConfirmation(Exception):
    """The requested transition no longer matches the target's state."""


def get_status_target(target_kind, target_id, *, for_update=False):
    if type(target_id) is not int or not 1 <= target_id <= MAX_RECORD_ID:
        raise UnknownStatusTarget
    if target_kind == PlatformStatusEvent.Target.BUSINESS:
        targets = Business.objects.all()
    elif target_kind == PlatformStatusEvent.Target.MANAGER:
        targets = get_user_model().objects.filter(
            is_staff=False,
            is_superuser=False,
            platform_admin_grant__isnull=True,
            business_memberships__role=BusinessMembership.Role.MANAGER,
            business_memberships__is_active=True,
        )
    else:
        raise UnknownStatusTarget

    if for_update:
        targets = targets.select_for_update(of=("self",))
    target = targets.filter(pk=target_id).first()
    if target is None:
        raise UnknownStatusTarget
    if for_update and target_kind == PlatformStatusEvent.Target.MANAGER:
        # Hold the eligible membership through the status update. The account
        # row is already locked before the membership, as in tenant writes.
        membership = BusinessMembership.objects.select_for_update().filter(
            user_id=target.pk, role=BusinessMembership.Role.MANAGER, is_active=True,
        ).first()
        if membership is None:
            raise UnknownStatusTarget
    return target


@transaction.atomic
def change_platform_status(request, *, target_kind, target_id, action, expected_version, reason, confirmed):
    """Recheck authorization and state while locking every affected row."""
    actor = current_platform_admin(request, for_update=True)
    if actor is None:
        raise PermissionDenied
    if confirmed is not True:
        raise ValidationError("Confirm this status change.")
    reason = reason.strip() if isinstance(reason, str) else ""
    if not 1 <= len(reason) <= REASON_LIMIT or "\x00" in reason:
        raise ValidationError(f"Enter a reason of up to {REASON_LIMIT} characters.")
    if type(expected_version) is not int or not 0 <= expected_version <= MAX_RECORD_ID:
        raise ValidationError("A valid status confirmation is required.")
    if action not in PlatformStatusEvent.Action.values:
        raise ValidationError("Unsupported status action.")

    target = get_status_target(target_kind, target_id, for_update=True)
    # A conflicting tenant transaction can hold the target lock long enough
    # for the WebAuthn proof to expire. The original actor locks are still held.
    if current_platform_admin(request) != actor:
        raise PermissionDenied
    new_status = action == PlatformStatusEvent.Action.REACTIVATE
    if target.access_version != expected_version or target.is_active == new_status:
        raise StaleStatusConfirmation

    previous_status = target.is_active
    target.is_active = new_status
    # The existing TORY-73 database trigger increments the access version.
    target.save(update_fields=["is_active"])
    return PlatformStatusEvent.objects.create(
        actor=actor, target_kind=target_kind, target_id=target.pk, action=action,
        before_active=previous_status, after_active=new_status, reason=reason,
    )
