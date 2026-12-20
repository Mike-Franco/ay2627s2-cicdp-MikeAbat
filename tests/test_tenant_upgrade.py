from io import StringIO
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from catalogue.models import InventoryProduct
from inventory_access.models import Business, BusinessMembership, InventoryAssignment
from receiving.models import ReceivingBatch, ReceiptAuditEvent
from receiving.services import receive_manual

from .test_tenant_suspension import workspace


CA1 = [
    ("accounts", "0004_user_profile"),
    ("inventory_access", "0005_inventory_access_audit"),
    ("catalogue", "0013_product_supplier_name"),
    ("receiving", "0023_audit_activity_indexes"),
]


class TenantUpgradeTests(TransactionTestCase):
    def test_conflicted_upgrade_stops_and_clean_upgrade_preserves_ca1_rows(self):
        _, actor, shelf, product = workspace()
        batch, _ = receive_manual(user_id=actor.pk, inventory_id=shelf.pk, product_id=product.pk,
                                  request_token=uuid4(), quantity_units=7, expiry_date=None)
        audit_id = batch.audit_event.pk
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(CA1)
        old = executor.loader.project_state(CA1).apps
        user_model = old.get_model("accounts", "User")
        business_model = old.get_model("inventory_access", "Business")
        user = user_model.objects.create(email="legacy-manager@example.test", is_staff=True, is_superuser=True)
        business = business_model.objects.create(name="CA1 business")
        membership = old.get_model("inventory_access", "BusinessMembership").objects.create(
            business_id=business.pk, user_id=user.pk, role="manager",
        )
        inventory = old.get_model("inventory_access", "Inventory").objects.create(business_id=business.pk, name="CA1")
        assignment = old.get_model("inventory_access", "InventoryAssignment").objects.create(
            inventory_id=inventory.pk, membership_id=membership.pk,
        )

        try:
            report = StringIO()
            with self.assertRaises(CommandError):
                call_command("check_phase2_memberships", stdout=report)
            self.assertIn("superusers with tenant memberships: 1", report.getvalue())

            with self.assertRaisesMessage(DatabaseError, "Phase 2 membership conflicts found"):
                MigrationExecutor(connection).migrate(latest)
            self.assertTrue(user_model.objects.get(pk=user.pk).is_superuser)
        finally:
            # Resolve the conflict in the disposable fixture and restore the
            # test schema, even if an assertion fails.
            user_model.objects.filter(pk=user.pk).update(is_staff=False, is_superuser=False)
            MigrationExecutor(connection).migrate(latest)

        upgraded = Business.objects.get(pk=business.pk)
        self.assertTrue(upgraded.is_active)
        self.assertEqual(upgraded.access_version, 0)
        self.assertEqual(BusinessMembership.objects.get(pk=membership.pk).user_id, user.pk)
        self.assertEqual(InventoryAssignment.objects.get(pk=assignment.pk).inventory_id, inventory.pk)
        self.assertEqual(ReceivingBatch.objects.get(pk=batch.pk).actor_id, actor.pk)
        self.assertEqual(ReceiptAuditEvent.objects.get(pk=audit_id).batch_id, batch.pk)
        self.assertEqual(InventoryProduct.objects.get(pk=batch.inventory_product_id).physical_quantity_units, 7)
