from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TransactionTestCase

from catalogue.models import InventoryProduct
from inventory_access.models import Business
from receiving.commit_times import tracking_enabled
from receiving.csv_import import import_stock_csv

from .test_tenant_suspension import workspace


class SuspendedTenantScheduledIntegrityTests(TransactionTestCase):
    def test_scheduled_job_finalizes_committed_import_without_changing_suspended_stock(self):
        if not tracking_enabled():
            self.skipTest("Local PostgreSQL track_commit_timestamp is off; CI enables it.")

        business, manager, inventory, product = workspace()
        with patch("receiving.csv_import.finalize_stock_import", return_value=False):
            record = import_stock_csv(
                user_id=manager.pk,
                inventory_id=inventory.pk,
                raw_bytes=b"sku,change\nT73,+1\n",
            )

        record.refresh_from_db()
        self.assertEqual(record.commit_attribution, "pending")
        self.assertIsNotNone(record.origin_xid)
        self.assertIsNone(record.actual_committed_at)
        link = InventoryProduct.objects.get(inventory=inventory, product=product)
        self.assertEqual(link.physical_quantity_units, 1)

        Business.objects.filter(pk=business.pk).update(is_active=False)
        call_command("finalize_commit_times", stdout=StringIO())
        record.refresh_from_db()
        self.assertEqual(record.commit_attribution, "resolved")
        self.assertIsNotNone(record.actual_committed_at)
        committed_at = record.actual_committed_at

        call_command("finalize_commit_times", stdout=StringIO())
        record.refresh_from_db()
        link.refresh_from_db()
        business.refresh_from_db()
        self.assertEqual(record.actual_committed_at, committed_at)
        self.assertEqual(link.physical_quantity_units, 1)
        self.assertFalse(business.is_active)
