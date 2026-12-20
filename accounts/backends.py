from django.contrib.auth.backends import ModelBackend

from .models import PlatformAdminGrant


class TenantBackend(ModelBackend):
    def user_can_authenticate(self, user):
        if not super().user_can_authenticate(user):
            return False
        if user.tenant_access is not None:
            return user.tenant_access.is_active
        return not PlatformAdminGrant.objects.filter(user_id=user.pk).exists()
