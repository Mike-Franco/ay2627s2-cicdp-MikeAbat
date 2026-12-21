"""Confirmation and receipt views for Platform Admin status operations."""

from django import forms
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_http_methods

from .models import PlatformStatusEvent
from .platform_actions import (
    MAX_RECORD_ID,
    REASON_LIMIT,
    StaleStatusConfirmation,
    UnknownStatusTarget,
    change_platform_status,
    get_status_target,
)
from .platform_authorization import current_platform_admin


class StatusConfirmationForm(forms.Form):
    expected_version = forms.IntegerField(min_value=0, max_value=MAX_RECORD_ID, widget=forms.HiddenInput)
    reason = forms.CharField(
        max_length=REASON_LIMIT,
        help_text="Record the operational reason and leave out customer data.",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4}),
    )
    confirmed = forms.BooleanField(label="I confirm this access change")


def _require_platform_access(request):
    if current_platform_admin(request) is None:
        raise Http404


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def confirm_status(request, kind, target_id, action):
    _require_platform_access(request)
    if action not in PlatformStatusEvent.Action.values:
        raise Http404
    try:
        target = get_status_target(kind, target_id)
    except UnknownStatusTarget as error:
        raise Http404 from error

    can_change = target.is_active != (action == PlatformStatusEvent.Action.REACTIVATE)
    form = StatusConfirmationForm(initial={"expected_version": target.access_version})
    status = 200
    if request.method == "POST":
        form = StatusConfirmationForm(request.POST)
        status = 400
        if form.is_valid():
            try:
                event = change_platform_status(
                    request, target_kind=kind, target_id=target_id, action=action, **form.cleaned_data,
                )
            except UnknownStatusTarget as error:
                raise Http404 from error
            except StaleStatusConfirmation:
                form.add_error(None, "The access status has changed. Review the current status before trying again.")
                status = 409
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return redirect("platform_actions:receipt", event_id=event.pk)

    return render(request, "accounts/platform_status_confirm.html", {
        "public_auth_page": True,
        "target_name": target.name if kind == PlatformStatusEvent.Target.BUSINESS else target.email,
        "target_kind": PlatformStatusEvent.Target(kind).label,
        "action": PlatformStatusEvent.Action(action).label,
        "can_change": can_change,
        "stale": status == 409,
        "form": form,
    }, status=status)


@never_cache
@require_GET
def status_receipt(request, event_id):
    _require_platform_access(request)
    if not 1 <= event_id <= MAX_RECORD_ID:
        raise Http404
    event = get_object_or_404(PlatformStatusEvent, pk=event_id)
    return render(request, "accounts/platform_status_receipt.html", {"public_auth_page": True, "event": event})
