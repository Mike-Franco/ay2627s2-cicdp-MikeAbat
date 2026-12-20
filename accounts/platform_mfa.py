"""Local Platform Admin prototype with isolated password and WebAuthn checks."""

import json
from functools import wraps
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from allauth.mfa.models import Authenticator
from allauth.mfa.webauthn.internal import auth as webauthn

from .models import PlatformAdminGrant
from .throttle import check_and_authenticate


PENDING = "tory_platform_pending"
VERIFIED = "tory_platform_verified"
CHALLENGE_SECONDS = 120
VERIFIED_SECONDS = 300
GENERIC_ERROR = "The Platform Admin request was unsuccessful. Start again."


class OperatorCredentialsForm(forms.Form):
    email = forms.EmailField()
    password = forms.CharField(strip=False, max_length=4096)


def local_operator_view(view):
    @never_cache
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if (
            not settings.PLATFORM_MFA_PROTOTYPE
            or settings.DJANGO_ENV not in {"development", "test"}
            or request.get_host().partition(":")[0] != "localhost"
            or request.META.get("REMOTE_ADDR") not in {"127.0.0.1", "::1"}
            or request.user.is_authenticated
        ):
            raise Http404
        return view(request, *args, **kwargs)
    return wrapper


def _render(request, view_name, *, error=None, **context):
    return render(request, "accounts/platform_mfa.html", {
        "public_auth_page": True, "view_name": view_name, "error": error, **context,
    }, status=400 if error else 200)


def _grant_for_email(email):
    return PlatformAdminGrant.objects.filter(user__email__iexact=email, revoked_at__isnull=True).select_related(
        "user",
    ).first()


def _lock_grant(grant):
    user = get_user_model().objects.select_for_update().get(pk=grant.user_id)
    current = PlatformAdminGrant.objects.select_for_update().filter(pk=grant.pk, revoked_at__isnull=True).first()
    if current is not None:
        current.user = user
    return current


def _clear_pending(request):
    request.session.pop(PENDING, None)
    webauthn.clear_state()


def _set_challenge(request, grant, mode, options):
    request.session.pop(VERIFIED, None)
    request.session.cycle_key()
    grant.challenge_id = uuid4()
    grant.save(update_fields=["challenge_id"])
    request.session[PENDING] = {
        "grant": grant.pk, "nonce": str(grant.challenge_id), "mode": mode, "at": timezone.now().timestamp(),
    }
    return _render(request, "challenge", options=options, mode=mode)


def _password_grant(email, password):
    grant = _grant_for_email(email)
    if grant is None or not grant.user.is_active:
        make_password(password)
        return None
    return grant if grant.user.check_password(password) else None


@local_operator_view
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def start_login(request):
    if request.method == "GET":
        return _render(request, "sign-in")
    _clear_pending(request)
    form = OperatorCredentialsForm(request.POST)
    valid = form.is_valid()
    email = form.cleaned_data["email"] if valid else request.POST.get("email", "")
    password = form.cleaned_data["password"] if valid else ""
    grant, _ = check_and_authenticate(
        f"operator-login:{email}", password, f"operator:{request.META['REMOTE_ADDR']}",
        lambda _identity, secret: _password_grant(email, secret) if valid else None,
    )
    if grant is not None:
        with transaction.atomic():
            current = _lock_grant(grant)
            if (current and current.user.is_active and constant_time_compare(current.user.password, grant.user.password)
                    and Authenticator.objects.filter(user=current.user, type=Authenticator.Type.WEBAUTHN).exists()):
                return _set_challenge(request, current, "sign-in", webauthn.begin_authentication(current.user))
    return _render(request, "sign-in", error=GENERIC_ERROR)


def _consume_enrollment(email, code):
    candidate = _grant_for_email(email)
    if candidate is None:
        make_password(code)
        return None
    with transaction.atomic():
        grant = _lock_grant(candidate)
        if (
            grant is None or grant.user.is_active or not grant.user.has_usable_password()
            or grant.enrollment_expires_at is None or grant.enrollment_expires_at <= timezone.now()
            or not check_password(code, grant.enrollment_digest)
        ):
            return None
        grant.enrollment_digest = ""
        grant.enrollment_expires_at = None
        grant.save(update_fields=["enrollment_digest", "enrollment_expires_at"])
        return grant


@local_operator_view
@sensitive_post_parameters("code")
@require_http_methods(["GET", "POST"])
def start_enrollment(request):
    if request.method == "GET":
        return _render(request, "enroll")
    _clear_pending(request)
    # Reuse email validation and throttle storage without sharing tenant login buckets.
    form = OperatorCredentialsForm({"email": request.POST.get("email", ""), "password": request.POST.get("code", "")})
    valid = form.is_valid()
    email = form.cleaned_data["email"] if valid else request.POST.get("email", "")
    code = form.cleaned_data["password"] if valid else ""
    with transaction.atomic():
        grant, _ = check_and_authenticate(
            f"operator-enroll:{email}", code, f"operator:{request.META['REMOTE_ADDR']}",
            lambda _identity, secret: _consume_enrollment(email, secret) if valid and len(secret) <= 256 else None,
        )
        if grant is not None:
            options = webauthn.begin_registration(grant.user, passwordless=False)
            return _set_challenge(request, grant, "enroll", options)
    return _render(request, "enroll", error=GENERIC_ERROR)


def _fresh(timestamp, seconds):
    return isinstance(timestamp, (int, float)) and 0 <= timezone.now().timestamp() - timestamp < seconds


def _complete(grant, mode, data):
    if not isinstance(data, dict):
        raise ValidationError(GENERIC_ERROR)
    if mode == "enroll" and not grant.user.is_active:
        webauthn.parse_registration_response(data)
        webauthn.complete_registration(data)
        webauthn.WebAuthn.add(grant.user, "Operator key", data)
        grant.user.is_active = True
        grant.user.save(update_fields=["is_active"])
        return None
    if mode != "sign-in" or not grant.user.is_active:
        raise ValidationError(GENERIC_ERROR)
    webauthn.parse_authentication_response(data)
    authenticator = webauthn.complete_authentication(grant.user, data)
    authenticator.record_usage()
    return authenticator


@local_operator_view
@sensitive_post_parameters("credential")
@require_POST
def verify(request):
    pending = request.session.pop(PENDING, None)
    authenticator = None
    completed = False
    if pending and _fresh(pending["at"], CHALLENGE_SECONDS):
        candidate = PlatformAdminGrant.objects.filter(pk=pending["grant"]).first()
        if candidate is not None:
            with transaction.atomic():
                grant = _lock_grant(candidate)
                if grant is not None and str(grant.challenge_id) == pending["nonce"]:
                    grant.challenge_id = None
                    grant.save(update_fields=["challenge_id"])
                    raw = request.POST.get("credential", "")
                    try:
                        if len(raw) > 32768:
                            raise ValidationError(GENERIC_ERROR)
                        authenticator = _complete(grant, pending["mode"], json.loads(raw))
                        completed = True
                    except (ValidationError, ValueError, TypeError, KeyError):
                        pass
    webauthn.clear_state()
    if not completed:
        return _render(request, "sign-in", error=GENERIC_ERROR)
    if authenticator is None:
        return redirect(reverse("platform-admin-login"))
    request.session.cycle_key()
    request.session[VERIFIED] = {
        "grant": grant.pk, "version": grant.user.access_version, "key": authenticator.pk,
        "at": timezone.now().timestamp(),
    }
    return redirect(reverse("platform-admin-status"))


@local_operator_view
@require_GET
def status(request):
    proof = request.session.get(VERIFIED)
    if proof and _fresh(proof["at"], VERIFIED_SECONDS):
        if Authenticator.objects.filter(
            pk=proof["key"], type=Authenticator.Type.WEBAUTHN, user__is_active=True,
            user__access_version=proof["version"], user__platform_admin_grant=proof["grant"],
            user__platform_admin_grant__revoked_at__isnull=True,
        ).exists():
            return _render(request, "verified")
    request.session.pop(VERIFIED, None)
    return redirect(reverse("platform-admin-login"))


@local_operator_view
@require_POST
def sign_out(request):
    _clear_pending(request)
    request.session.pop(VERIFIED, None)
    request.session.cycle_key()
    return redirect(reverse("platform-admin-login"))
