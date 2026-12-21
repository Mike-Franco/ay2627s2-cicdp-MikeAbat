from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, close_old_connections, transaction
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import include, path, reverse
from django.utils import timezone

from accounts.models import PlatformAdminGrant, PlatformStatusEvent
from accounts.platform_actions import (
    StaleStatusConfirmation, UnknownStatusTarget, change_platform_status, get_status_target,
)
from accounts.platform_authorization import VERIFIED, VERIFIED_SECONDS
from config.urls import urlpatterns as tory_urls
from inventory_access.models import Business, BusinessMembership


urlpatterns = list(tory_urls)
if not any(getattr(pattern, "namespace", None) == "platform_actions" for pattern in urlpatterns):
    urlpatterns += [path("platform-admin/actions/", include("accounts.platform_action_urls"))]


def operator_proof(label):
    from allauth.mfa.models import Authenticator

    operator = get_user_model().objects.create_user(email=f"{label}@example.test")
    grant = PlatformAdminGrant.objects.create(user=operator)
    key = Authenticator.objects.create(user=operator, type=Authenticator.Type.WEBAUTHN, data={})
    return grant, {
        "user": operator.pk, "grant": grant.pk, "key": key.pk,
        "version": operator.access_version, "at": timezone.now().timestamp(),
    }


def platform_request(proof):
    request = RequestFactory().post("/", HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
    request.user = AnonymousUser()
    request.session = {VERIFIED: proof}
    return request


def status_kwargs(target, kind="business", action="suspend"):
    return {
        "target_kind": kind, "target_id": target.pk, "action": action,
        "expected_version": target.access_version, "confirmed": True, "reason": "Owner request 123",
    }


@skipUnless(settings.PLATFORM_MFA_PROTOTYPE, "The local WebAuthn prototype is opt-in.")
@override_settings(ROOT_URLCONF=__name__)
class PlatformActionsTests(TestCase):
    def setUp(self):
        self.business = Business.objects.create(name="Tory retailer")
        self.manager = get_user_model().objects.create_user(email="manager-actions@example.test")
        self.membership = BusinessMembership.objects.create(
            business=self.business, user=self.manager, role=BusinessMembership.Role.MANAGER,
        )
        self.actor, self.proof = operator_proof("audited-operator")
        self.request = platform_request(self.proof)

    def test_business_suspension_and_reactivation_each_append_one_event(self):
        before_version = self.business.access_version
        first = change_platform_status(self.request, **status_kwargs(self.business))
        self.business.refresh_from_db()
        self.assertFalse(self.business.is_active)
        self.assertEqual(self.business.access_version, before_version + 1)
        second = change_platform_status(self.request, **status_kwargs(self.business, action="reactivate"))
        self.business.refresh_from_db()
        self.assertTrue(self.business.is_active)
        self.assertEqual(self.business.access_version, before_version + 2)
        self.assertEqual(list(PlatformStatusEvent.objects.all()), [second, first])
        self.assertEqual(first.actor, self.actor)
        self.assertEqual(first.target_id, self.business.pk)
        self.assertTrue(first.before_active)
        self.assertFalse(first.after_active)
        self.assertEqual(first.reason, "Owner request 123")

    def test_manager_suspension_and_reactivation_preserve_membership_and_privileges(self):
        change_platform_status(self.request, **status_kwargs(self.manager, kind="manager"))
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.is_active)
        self.assertEqual(self.manager.access_version, 1)
        change_platform_status(self.request, **status_kwargs(self.manager, kind="manager", action="reactivate"))
        self.manager.refresh_from_db()
        self.membership.refresh_from_db()
        self.assertTrue(self.manager.is_active)
        self.assertTrue(self.membership.is_active)
        self.assertFalse(self.manager.is_staff)
        self.assertFalse(self.manager.is_superuser)
        self.assertEqual(self.membership.role, BusinessMembership.Role.MANAGER)
        self.assertTrue(self.business.is_active)
        self.assertEqual(PlatformStatusEvent.objects.filter(target_kind="manager").count(), 2)

    def test_only_ordinary_active_memberships_are_manager_targets(self):
        users = get_user_model().objects
        staff = users.create_user(email="staff-actions@example.test")
        BusinessMembership.objects.create(business=self.business, user=staff, role=BusinessMembership.Role.STAFF)
        emergency = users.create_superuser(email="emergency-actions@example.test")
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])
        for target in (staff, emergency, self.actor.user, self.manager):
            with self.subTest(target=target.pk):
                with self.assertRaises(UnknownStatusTarget):
                    change_platform_status(self.request, **status_kwargs(target, kind="manager"))
        self.assertFalse(PlatformStatusEvent.objects.exists())

    def test_revoked_and_expired_proofs_cannot_transition(self):
        args = status_kwargs(self.business)
        self.request.session[VERIFIED] = {**self.proof, "at": self.proof["at"] - VERIFIED_SECONDS}
        with self.assertRaises(PermissionDenied):
            change_platform_status(self.request, **args)
        self.request.session[VERIFIED] = self.proof
        self.actor.revoked_at = timezone.now()
        self.actor.save(update_fields=["revoked_at"])
        with self.assertRaises(PermissionDenied):
            change_platform_status(self.request, **args)
        self.business.refresh_from_db()
        self.assertTrue(self.business.is_active)
        self.assertFalse(PlatformStatusEvent.objects.exists())

    def test_proof_expiring_during_target_lock_wait_cannot_transition(self):
        now = timezone.now()
        clock = now

        def resolve_after_wait(*args, **kwargs):
            nonlocal clock
            target = get_status_target(*args, **kwargs)
            clock = now + timedelta(seconds=VERIFIED_SECONDS)
            return target

        with (
            patch("accounts.platform_actions.get_status_target", side_effect=resolve_after_wait),
            patch("accounts.platform_authorization.timezone.now", side_effect=lambda: clock),
            self.assertRaises(PermissionDenied),
        ):
            change_platform_status(self.request, **status_kwargs(self.business))
        self.business.refresh_from_db()
        self.assertTrue(self.business.is_active)
        self.assertFalse(PlatformStatusEvent.objects.exists())

    def test_missing_confirmation_and_reason_cannot_transition(self):
        args = status_kwargs(self.business)
        for invalid in ({"confirmed": False}, {"reason": "  "}, {"reason": "a" * 501}, {"reason": "null\x00char"}):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError):
                    change_platform_status(self.request, **(args | invalid))
        self.business.refresh_from_db()
        self.assertTrue(self.business.is_active)
        self.assertFalse(PlatformStatusEvent.objects.exists())

    def test_duplicate_and_stale_confirmation_do_not_append_events(self):
        original = status_kwargs(self.business)
        change_platform_status(self.request, **original)
        with self.assertRaises(StaleStatusConfirmation):
            change_platform_status(self.request, **original)
        self.business.refresh_from_db()
        change_platform_status(self.request, **status_kwargs(self.business, action="reactivate"))
        with self.assertRaises(StaleStatusConfirmation):
            change_platform_status(self.request, **original)
        self.assertEqual(PlatformStatusEvent.objects.count(), 2)

    def test_audit_insert_failure_rolls_back_status_and_access_version(self):
        with patch("accounts.platform_actions.PlatformStatusEvent.objects.create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                change_platform_status(self.request, **status_kwargs(self.business))
        self.business.refresh_from_db()
        self.assertTrue(self.business.is_active)
        self.assertEqual(self.business.access_version, 0)
        self.assertFalse(PlatformStatusEvent.objects.exists())

    def test_postgresql_rejects_updates_and_deletes_of_audit_events(self):
        event = change_platform_status(self.request, **status_kwargs(self.business))
        events = PlatformStatusEvent.objects.filter(pk=event.pk)
        with self.assertRaises(IntegrityError) as update, transaction.atomic():
            events.update(reason="Overwrite")
        with self.assertRaises(IntegrityError) as delete, transaction.atomic():
            events.delete()
        for failure in (update, delete):
            self.assertEqual(failure.exception.__cause__.diag.constraint_name, "platform_status_event_immutable")
        event.refresh_from_db()
        self.assertEqual(event.reason, "Owner request 123")

    def test_confirmation_and_csrf_protect_http_transition(self):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
        url = reverse("platform_actions:confirm", args=("business", self.business.pk, "suspend"))
        data = {"expected_version": 0, "confirmed": "on", "reason": "Owner request"}
        self.assertEqual(client.get(url).status_code, 404)
        session = client.session
        session[VERIFIED] = self.proof
        session.save()

        response = client.get(url)
        self.assertContains(response, self.business.name)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(client.post(url, data).status_code, 403)
        csrf = client.cookies["csrftoken"].value
        self.assertEqual(client.post(url, {**data, "confirmed": ""}, HTTP_X_CSRFTOKEN=csrf).status_code, 400)
        self.assertFalse(PlatformStatusEvent.objects.exists())
        successful = client.post(url, data, HTTP_X_CSRFTOKEN=csrf)
        event = PlatformStatusEvent.objects.get()
        self.assertRedirects(successful, reverse("platform_actions:receipt", args=(event.pk,)))
        self.assertEqual(client.post(url, data, HTTP_X_CSRFTOKEN=csrf).status_code, 409)
        self.assertEqual(PlatformStatusEvent.objects.count(), 1)

    def test_tenant_session_cannot_use_platform_actions_even_with_proof(self):
        client = Client(HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
        client.force_login(self.manager)
        session = client.session
        session[VERIFIED] = self.proof
        session.save()
        url = reverse("platform_actions:confirm", args=("business", self.business.pk, "suspend"))
        self.assertEqual(client.get(url).status_code, 404)
        self.assertFalse(PlatformStatusEvent.objects.exists())


@skipUnless(settings.PLATFORM_MFA_PROTOTYPE, "The local WebAuthn prototype is opt-in.")
class PlatformActionsRaceTests(TransactionTestCase):
    def test_concurrent_duplicate_transitions_write_once(self):
        business = Business.objects.create(name="Concurrent business")
        proofs = [operator_proof(label)[1] for label in ("operation-one", "operation-two")]
        barrier = Barrier(2)

        def run(proof):
            close_old_connections()
            request = platform_request(proof)
            try:
                barrier.wait(timeout=10)
                try:
                    return change_platform_status(request, **status_kwargs(business)).pk
                except StaleStatusConfirmation:
                    return None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run, proof) for proof in proofs]
            outcomes = [future.result(timeout=15) for future in futures]
        event = PlatformStatusEvent.objects.get()
        self.assertCountEqual(outcomes, [event.pk, None])
        business.refresh_from_db()
        self.assertFalse(business.is_active)
        self.assertEqual(business.access_version, 1)
