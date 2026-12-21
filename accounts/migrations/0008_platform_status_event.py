import django.db.models.deletion
from django.db import migrations, models


AUDIT_GUARD = """
CREATE FUNCTION tory_prevent_platform_status_event_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'platform_status_event_immutable',
        MESSAGE = 'Platform status audit events are immutable.';
END;
$$;

CREATE TRIGGER platform_status_event_immutable
BEFORE UPDATE OR DELETE ON accounts_platformstatusevent
FOR EACH ROW EXECUTE FUNCTION tory_prevent_platform_status_event_mutation();
"""

REMOVE_AUDIT_GUARD = """
DROP TRIGGER platform_status_event_immutable ON accounts_platformstatusevent;
DROP FUNCTION tory_prevent_platform_status_event_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_platform_admin_enrollment")]

    operations = [
        migrations.CreateModel(
            name="PlatformStatusEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("target_kind", models.CharField(choices=[("business", "Business"), ("manager", "Manager")], max_length=8)),
                ("target_id", models.PositiveBigIntegerField()),
                ("action", models.CharField(choices=[("suspend", "Suspend"), ("reactivate", "Reactivate")], max_length=10)),
                ("before_active", models.BooleanField()),
                ("after_active", models.BooleanField()),
                ("reason", models.CharField(max_length=500)),
                ("occurred_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="status_events",
                    to="accounts.platformadmingrant",
                )),
            ],
            options={
                "ordering": ("-occurred_at", "-pk"),
                "indexes": [
                    models.Index(fields=["target_kind", "target_id", "-occurred_at"], name="platform_status_target_idx"),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(target_kind__in=["business", "manager"], target_id__gt=0),
                        name="platform_status_known_target",
                    ),
                    models.CheckConstraint(
                        condition=~models.Q(reason__regex=r"^\s*$"), name="platform_status_requires_reason",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(action="suspend", before_active=True, after_active=False)
                        | models.Q(action="reactivate", before_active=False, after_active=True),
                        name="platform_status_action_matches_change",
                    ),
                ],
            },
        ),
        migrations.RunSQL(AUDIT_GUARD, REMOVE_AUDIT_GUARD),
    ]
