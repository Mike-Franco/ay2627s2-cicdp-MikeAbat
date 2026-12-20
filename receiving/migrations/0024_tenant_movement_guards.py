from django.db import migrations


TABLES = ("receivingbatch", "stockimport", "stockout", "stockadjustment", "stockdisposal")


class Migration(migrations.Migration):
    dependencies = [
        ("receiving", "0023_audit_activity_indexes"),
        ("catalogue", "0014_tenant_write_guards"),
    ]

    operations = [
        migrations.RunSQL(
            """
            CREATE FUNCTION tory_check_movement_business() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                PERFORM tory_active_actor(NEW.actor_id);
                PERFORM tory_active_business((
                    SELECT business_id FROM inventory_access_inventory WHERE id = NEW.inventory_id
                ));
                RETURN NEW;
            END $$;
            CREATE FUNCTION tory_check_coverage_business() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                PERFORM tory_active_actor(NEW.actor_id);
                PERFORM tory_active_business((
                    SELECT inventory.business_id FROM receiving_demandcoverageday coverage
                    JOIN catalogue_inventoryproduct link ON link.id = coverage.inventory_product_id
                    JOIN inventory_access_inventory inventory ON inventory.id = link.inventory_id
                    WHERE coverage.id = NEW.coverage_day_id
                ));
                RETURN NEW;
            END $$;
            CREATE TRIGGER tory_tenant_coverage_write BEFORE INSERT ON receiving_demandcoverageevent
            FOR EACH ROW EXECUTE FUNCTION tory_check_coverage_business();
            """ + "".join(
                f"""
                CREATE TRIGGER a_tory_tenant_movement_write BEFORE INSERT ON receiving_{table}
                FOR EACH ROW EXECUTE FUNCTION tory_check_movement_business();
                """ for table in TABLES
            ),
            "".join(f"DROP TRIGGER a_tory_tenant_movement_write ON receiving_{table};\n" for table in TABLES) + """
            DROP TRIGGER tory_tenant_coverage_write ON receiving_demandcoverageevent;
            DROP FUNCTION tory_check_coverage_business();
            DROP FUNCTION tory_check_movement_business();
            """,
        ),
    ]
