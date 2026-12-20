"""PostgreSQL locks shared by tenant writes and credential lifecycle checks."""

from django.db import connection


def lock_active_business(business_id):
    """Return the current access version while blocking business status changes."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT is_active, access_version FROM inventory_access_business WHERE id = %s FOR SHARE",
            [business_id],
        )
        row = cursor.fetchone()
    return row[1] if row and row[0] else None


def lock_user_business_version(user):
    """Recheck a user's tenant after the caller has locked the account."""
    business_id = user.business_memberships.values_list("business_id", flat=True).first()
    if business_id is None:
        return 0
    return lock_active_business(business_id)
