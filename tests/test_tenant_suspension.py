from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.invitations import StaffInvitationError, prepare_staff_invitation, redeem_staff_invitation
from accounts.invitations import replace_staff_invitation
from accounts.password_resets import ACKNOWLEDGEMENT, PasswordResetError, redeem_password_reset, request_password_reset
from catalogue.models import InventoryProduct, Product
from inventory_access.authorization import authorized_inventories
from inventory_access.models import Business, BusinessMembership, Inventory, InventoryAssignment
from receiving.models import ReceivingBatch
from receiving.services import ReceiptRejected, receive_manual


PASSWORD = "long-test-only-passphrase"
REPLACEMENT = "different-test-passphrase"


def workspace():
    business = Business.objects.create(name="Scoped business")
    manager = get_user_model().objects.create_user(email="tenant@example.test", password=PASSWORD)
    membership = BusinessMembership.objects.create(business=business, user=manager, role="manager")
    inventory = Inventory.objects.create(business=business, name="Stock")
    InventoryAssignment.objects.create(membership=membership, inventory=inventory)
    product = Product.objects.create(business=business, sku="T73", name="Item", base_unit_label="each",
                                     expiry_tracking_required=False)
    InventoryProduct.objects.create(inventory=inventory, product=product)
    return business, manager, inventory, product


class TenantSuspensionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.business, cls.manager, cls.inventory, cls.product = workspace()

    def set_status(self, active):
        Business.objects.filter(pk=self.business.pk).update(is_active=active)

    def sign_in(self, client):
        return client.post(reverse("login"), {"email": self.manager.email, "password": PASSWORD})

    def test_business_suspension_blocks_sign_in_export_and_unseen_sessions(self):
        first = Client()
        unseen = Client()
        self.assertEqual(self.sign_in(first).status_code, 302)
        self.assertEqual(self.sign_in(unseen).status_code, 302)
        export = reverse("export-inventory-stock", args=[self.inventory.pk])
        self.assertEqual(first.get(export).status_code, 200)

        self.set_status(False)
        self.assertEqual(first.get(export).headers["Location"], reverse("login"))
        self.assertEqual(self.sign_in(Client()).status_code, 200)
        self.assertFalse(authorized_inventories(self.manager).exists())

        self.set_status(True)
        self.assertEqual(unseen.get(export).headers["Location"], reverse("login"))
        self.assertEqual(self.sign_in(unseen).status_code, 302)
        self.assertEqual(unseen.get(export).status_code, 200)

    def test_account_suspension_revokes_session_even_after_reactivation(self):
        self.assertEqual(self.sign_in(self.client).status_code, 302)
        account = get_user_model().objects.filter(pk=self.manager.pk)
        account.update(is_active=False)
        account.update(is_active=True)
        self.assertEqual(self.client.get(reverse("account")).headers["Location"], reverse("login"))
        self.assertEqual(self.sign_in(self.client).status_code, 302)

    def test_pending_invitation_and_reset_cannot_revive(self):
        def invite():
            return prepare_staff_invitation(
                self.manager, business_id=self.business.pk, target_email="new-staff@example.test",
                inventory_ids=[self.inventory.pk],
            )

        old_invite = invite()
        old_reset = request_password_reset(self.manager.email, "192.0.2.10").credentials
        self.set_status(False)
        with self.assertRaises(StaffInvitationError):
            invite()
        with self.assertRaises(StaffInvitationError):
            replace_staff_invitation(self.manager, old_invite.invitation.pk)
        with self.assertRaises(StaffInvitationError):
            redeem_staff_invitation(old_invite.token, PASSWORD)
        blocked = request_password_reset(self.manager.email, "192.0.2.10")
        self.assertEqual(blocked.acknowledgement, ACKNOWLEDGEMENT)
        self.assertIsNone(blocked.credentials)
        with self.assertRaises(PasswordResetError):
            redeem_password_reset(old_reset.token, REPLACEMENT)

        self.set_status(True)
        with self.assertRaises(StaffInvitationError):
            redeem_staff_invitation(old_invite.token, PASSWORD)
        with self.assertRaises(PasswordResetError):
            redeem_password_reset(old_reset.token, REPLACEMENT)
        new_invite = invite()
        old_invite.invitation.refresh_from_db()
        self.assertEqual(old_invite.invitation.status, "revoked")
        self.assertEqual(redeem_staff_invitation(new_invite.token, PASSWORD).email, "new-staff@example.test")
        new_reset = request_password_reset(self.manager.email, "192.0.2.10").credentials
        self.assertTrue(redeem_password_reset(new_reset.token, REPLACEMENT).check_password(REPLACEMENT))

    def test_account_suspension_invalidates_preexisting_password_reset(self):
        credentials = request_password_reset(self.manager.email, "192.0.2.20").credentials
        user = get_user_model().objects.filter(pk=self.manager.pk)
        user.update(is_active=False)
        self.assertIsNone(request_password_reset(self.manager.email, "192.0.2.20").credentials)
        user.update(is_active=True)
        with self.assertRaises(PasswordResetError):
            redeem_password_reset(credentials.token, REPLACEMENT)

    def test_database_rejects_configuration_and_movement_writes(self):
        self.set_status(False)
        with self.assertRaises(IntegrityError) as error, transaction.atomic():
            Product.objects.filter(pk=self.product.pk).update(name="Blocked")
        self.assertEqual(error.exception.__cause__.diag.constraint_name, "tenant_business_active")
        link = InventoryProduct.objects.get(inventory=self.inventory, product=self.product)
        with self.assertRaises(IntegrityError) as error, transaction.atomic():
            ReceivingBatch.objects.create(actor=self.manager, inventory=self.inventory, product=self.product,
                                          inventory_product=link, request_token=uuid4(), quantity_units=1,
                                          remaining_quantity_units=1, unit_label_snapshot="each", receipt_sequence=1,
                                          received_at=timezone.now())
        self.assertEqual(error.exception.__cause__.diag.constraint_name, "tenant_business_active")
        self.assertEqual(ReceivingBatch.objects.count(), 0)


class TenantSuspensionRaceTests(TransactionTestCase):
    def setUp(self):
        self.business, self.manager, self.inventory, self.product = workspace()

    def receive(self):
        return receive_manual(user_id=self.manager.pk, inventory_id=self.inventory.pk, product_id=self.product.pk,
                              quantity_units=1, expiry_date=None, request_token=uuid4())

    def suspend(self):
        Business.objects.filter(pk=self.business.pk).update(is_active=False)

    def start_contender(self, pool, action):
        pids = Queue()

        def run():
            try:
                with transaction.atomic(), connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '10s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                    return action()
            finally:
                close_old_connections()

        future = pool.submit(run)
        pid = pids.get(timeout=5)
        deadline = monotonic() + 5
        with connection.cursor() as cursor:
            while monotonic() < deadline:
                cursor.execute("SELECT pg_blocking_pids(%s)", [pid])
                if cursor.fetchone()[0]:
                    return future
                if future.done():
                    future.result()
                    break
                sleep(0.02)
        self.fail("The contender did not wait on the tenant transaction.")

    def test_movement_authorized_first_can_commit_before_suspension(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.receive()
                suspension = self.start_contender(pool, self.suspend)
            suspension.result(timeout=10)
        self.business.refresh_from_db()
        self.assertFalse(self.business.is_active)
        self.assertEqual(ReceivingBatch.objects.count(), 1)

    def test_committed_suspension_denies_waiting_movement(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.suspend()
                movement = self.start_contender(pool, self.receive)
            with self.assertRaises(ReceiptRejected):
                movement.result(timeout=10)
        self.assertEqual(ReceivingBatch.objects.count(), 0)
