from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F

from .tenant_access import lock_active_business
from .models import BusinessMembership, Inventory, InventoryAssignment


def authorized_inventories(user):
    """Return active inventories explicitly assigned within active user memberships."""
    if not user.is_authenticated or not user.is_active:
        return Inventory.objects.none()
    return Inventory.objects.filter(
        is_active=True,
        business__is_active=True,
        assignments__is_active=True,
        assignments__membership__user=user,
        assignments__membership__user__is_active=True,
        assignments__membership__is_active=True,
        assignments__membership__business_id=F("business_id"),
    ).distinct()


def get_authorized_inventory(user, inventory_id):
    """Scope lookup before returning the object, so foreign IDs disclose no contents."""
    return authorized_inventories(user).get(pk=inventory_id)


def manager_memberships(user):
    """Active Manager memberships that may administer inventories."""
    if not user.is_authenticated or not user.is_active:
        return BusinessMembership.objects.none()
    return BusinessMembership.objects.filter(
        user=user, user__is_active=True, is_active=True, business__is_active=True, role=BusinessMembership.Role.MANAGER,
    )


def manageable_inventories(user):
    """Return assigned inventories, including inactive shelves awaiting reactivation."""
    return Inventory.objects.filter(
        assignments__is_active=True,
        assignments__membership__in=manager_memberships(user),
        assignments__membership__business_id=F("business_id"),
    ).distinct()


@transaction.atomic
def assign_staff_inventory(actor, staff_membership, inventory):
    """Assign Staff only where the Manager already has current same-business access."""
    if not actor.is_authenticated or not get_user_model().objects.select_for_update(no_key=True).filter(
        pk=actor.pk, is_active=True,
    ).exists():
        raise PermissionDenied
    if lock_active_business(staff_membership.business_id) is None:
        raise PermissionDenied
    actor_membership = BusinessMembership.objects.select_for_update(no_key=True).filter(
        user=actor,
        business=staff_membership.business,
        role=BusinessMembership.Role.MANAGER,
        is_active=True,
    ).first()
    if (
        actor_membership is None
        or staff_membership.role != BusinessMembership.Role.STAFF
        or not staff_membership.is_active
        or inventory.business_id != staff_membership.business_id
        or not InventoryAssignment.objects.filter(
            membership=actor_membership, inventory=inventory, is_active=True
        ).exists()
    ):
        raise PermissionDenied

    assignment = InventoryAssignment(membership=staff_membership, inventory=inventory)
    assignment.full_clean()
    assignment.save()
    return assignment
