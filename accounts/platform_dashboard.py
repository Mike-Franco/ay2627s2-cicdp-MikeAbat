"""Read-only metadata and health for verified Platform Admin operators."""

from functools import wraps

from django.db import DatabaseError
from django.db.models import Count, Q
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.models import PlatformStatusEvent
from accounts.platform_authorization import current_platform_admin
from catalogue.table_lists import TableControls, paginate, search_rows
from inventory_access.models import Business, BusinessMembership


ACTIVE_FILTER = (("", "All statuses"), ("active", "Active"), ("inactive", "Inactive"))
BUSINESS_FILTER = (("", "All statuses"), ("active", "Active"), ("inactive", "Suspended"))
ROLE_FILTER = (("", "All roles"), *BusinessMembership.Role.choices)
BUSINESS_SORTS = {"name": Lower("name"), "created": "created_at"}
BUSINESS_SORT_CHOICES = (
    ("name", "Name (A–Z)"), ("-name", "Name (Z–A)"),
    ("-created", "Newest first"), ("created", "Oldest first"),
)
USER_SORTS = {"email": Lower("user__email"), "joined": "user__date_joined"}
USER_SORT_CHOICES = (
    ("email", "Email (A–Z)"), ("-email", "Email (Z–A)"),
    ("-joined", "Newest first"), ("joined", "Oldest first"),
)


def _operator_read(view):
    @never_cache
    @require_safe
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if current_platform_admin(request) is None:
            raise Http404
        return view(request, *args, **kwargs)

    return wrapper


def _page(request, template, **context):
    return render(request, f"platform_dashboard/{template}.html", {
        "public_auth_page": True,
        **context,
    })


def _filter_active(rows, value, field):
    if value in {"active", "inactive"}:
        return rows.filter(**{field: value == "active"})
    return rows


def _tenant_users():
    return BusinessMembership.objects.filter(
        role__in=BusinessMembership.Role.values,
        user__is_staff=False,
        user__is_superuser=False,
        user__platform_admin_grant__isnull=True,
    ).values(
        "user_id", "role", "is_active", "business_id", "business__name", "business__is_active",
        "user__display_name", "user__email", "user__is_active", "user__date_joined",
    )


@_operator_read
def overview(request):
    try:
        businesses = Business.objects.aggregate(
            business_count=Count("pk"),
            suspended_count=Count("pk", filter=Q(is_active=False)),
        )
        accounts = _tenant_users().aggregate(
            manager_count=Count("pk", filter=Q(role=BusinessMembership.Role.MANAGER)),
            staff_count=Count("pk", filter=Q(role=BusinessMembership.Role.STAFF)),
        )
        recent = list(Business.objects.values("id", "name", "is_active", "created_at").order_by("-created_at", "-pk")[:8])
    except DatabaseError:
        # Coarse status only. Database details stay in the operational logs.
        return render(request, "platform_dashboard/unavailable.html", {"public_auth_page": True}, status=503)
    return _page(request, "overview", current="overview", metrics={**businesses, **accounts}, recent=recent)


@_operator_read
def businesses(request):
    controls = TableControls.from_request(request, BUSINESS_SORTS, default="name")
    rows = _filter_active(Business.objects.all(), request.GET.get("status"), "is_active")
    rows = search_rows(rows, controls.query, "name").values("id", "name", "is_active", "created_at")
    page = paginate(request, rows.order_by(controls.order(BUSINESS_SORTS), "pk"))
    visible = list(page.object_list)
    managers = dict(
        BusinessMembership.objects.filter(
            business_id__in=[row["id"] for row in visible], role=BusinessMembership.Role.MANAGER,
            user__is_staff=False, user__is_superuser=False, user__platform_admin_grant__isnull=True,
        ).order_by().values("business_id").annotate(count=Count("pk")).values_list("business_id", "count")
    )
    for row in visible:
        row["manager_count"] = managers.get(row["id"], 0)
    return _page(request, "businesses", current="businesses", rows=visible, page=page, toolbar=controls.toolbar(
        request, page, search_label="Search businesses", filters=(("status", "Business status", BUSINESS_FILTER),),
        sort_choices=BUSINESS_SORT_CHOICES,
    ))


@_operator_read
def business_detail(request, business_id):
    business = get_object_or_404(Business.objects.values("id", "name", "is_active", "created_at"), pk=business_id)
    managers = _tenant_users().filter(
        business_id=business_id, role=BusinessMembership.Role.MANAGER,
    ).order_by(Lower("user__email"), "user_id")
    page = paginate(request, managers)
    return _page(request, "business_detail", current="businesses", business=business, page=page)


@_operator_read
def users(request):
    controls = TableControls.from_request(request, USER_SORTS, default="email")
    rows = _filter_active(_tenant_users(), request.GET.get("status"), "user__is_active")
    role = request.GET.get("role")
    if role in BusinessMembership.Role.values:
        rows = rows.filter(role=role)
    rows = search_rows(rows, controls.query, "user__display_name", "user__email", "business__name")
    page = paginate(request, rows.order_by(controls.order(USER_SORTS), "user_id"))
    return _page(request, "users", current="users", page=page, toolbar=controls.toolbar(
        request, page, search_label="Search users", filters=(
            ("role", "Tenant role", ROLE_FILTER), ("status", "Account status", ACTIVE_FILTER),
        ), sort_choices=USER_SORT_CHOICES,
    ))


@_operator_read
def audit_history(request):
    sorts = {"date": "occurred_at"}
    controls = TableControls.from_request(request, sorts, default="-date")
    events = PlatformStatusEvent.objects.select_related("actor__user")
    filters = (
        ("target", "Target", (("", "All targets"), *PlatformStatusEvent.Target.choices)),
        ("action", "Action", (("", "All actions"), *PlatformStatusEvent.Action.choices)),
    )
    target = request.GET.get("target")
    action = request.GET.get("action")
    if target in PlatformStatusEvent.Target.values:
        events = events.filter(target_kind=target)
    if action in PlatformStatusEvent.Action.values:
        events = events.filter(action=action)
    events = search_rows(events, controls.query, "actor__user__email", "reason")
    page = paginate(request, events.order_by(controls.order(sorts), "-pk"))
    return _page(request, "audit_history", current="audit", page=page, toolbar=controls.toolbar(
        request, page, search_label="Search operator or reason", filters=filters,
        sort_choices=(("-date", "Newest first"), ("date", "Oldest first")),
    ))
