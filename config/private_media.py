"""Serve uploaded pictures through the same scope checks as the workspace."""

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.db.models import Exists, F, OuterRef
from django.http import FileResponse, Http404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.deactivation import visible_staff
from accounts.sessions import session_deadlines_valid
from inventory_access.authorization import authorized_inventories, manageable_inventories, manager_memberships
from inventory_access.models import BusinessMembership, InventoryAssignment


def _can_view_avatar(viewer, name):
    if viewer.photo.name == name:
        return True

    shared_inventory = InventoryAssignment.objects.filter(
        membership__user_id=OuterRef("pk"),
        inventory__in=authorized_inventories(viewer),
        membership__business_id=F("inventory__business_id"),
    )
    accounts = get_user_model().objects.filter(photo=name)
    # Historical assignments allow pictures beside previously recorded activity
    # in inventories the viewer can still access.
    if accounts.filter(Exists(shared_inventory)).exists():
        return True

    # Managers can see active team members in the inventory access editor,
    # including candidates assigned to a different inventory.
    managed_businesses = manageable_inventories(viewer).filter(is_active=True).order_by().values("business_id")
    editor_member = BusinessMembership.objects.filter(
        user_id=OuterRef("pk"), user__is_active=True, is_active=True, business_id__in=managed_businesses,
    )
    if accounts.filter(Exists(editor_member)).exists():
        return True

    return any(
        visible_staff(viewer.pk, business_id).filter(photo=name).exists()
        for business_id in manager_memberships(viewer).values_list("business_id", flat=True)
    )


@never_cache
@require_safe
def private_picture(request, folder, filename):
    if (
        not request.user.is_authenticated
        or not request.user.is_active
        or not session_deadlines_valid(request, timezone.now().timestamp())
    ):
        raise Http404
    name = f"{folder}/{filename}"
    if folder == "inventories":
        allowed = (
            authorized_inventories(request.user).filter(picture=name).exists()
            or manageable_inventories(request.user).filter(picture=name).exists()
        )
    else:
        allowed = _can_view_avatar(request.user, name)

    if not allowed:
        raise Http404
    try:
        picture = default_storage.open(name, "rb")
    except FileNotFoundError as error:
        raise Http404 from error

    response = FileResponse(picture, content_type="image/webp")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox; frame-ancestors 'none'"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return response
