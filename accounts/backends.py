from django.contrib.auth.backends import ModelBackend


class TenantBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return super().user_can_authenticate(user) and (user.tenant_access is None or user.tenant_access.is_active)
