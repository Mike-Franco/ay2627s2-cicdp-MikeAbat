from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("catalogue", "0013_product_supplier_name"),
        ("inventory_access", "0006_tenant_access"),
    ]

    operations = [
        migrations.RunSQL(
            """
            CREATE TRIGGER tory_tenant_category_write BEFORE INSERT OR UPDATE OR DELETE ON catalogue_category
            FOR EACH ROW EXECUTE FUNCTION tory_check_business_write();
            CREATE TRIGGER tory_tenant_product_write BEFORE INSERT OR UPDATE OR DELETE ON catalogue_product
            FOR EACH ROW EXECUTE FUNCTION tory_check_business_write();
            CREATE TRIGGER tory_tenant_product_link_write BEFORE INSERT OR UPDATE OR DELETE ON catalogue_inventoryproduct
            FOR EACH ROW EXECUTE FUNCTION tory_check_assignment_write();
            """,
            """
            DROP TRIGGER tory_tenant_product_link_write ON catalogue_inventoryproduct;
            DROP TRIGGER tory_tenant_product_write ON catalogue_product;
            DROP TRIGGER tory_tenant_category_write ON catalogue_category;
            """,
        ),
    ]
