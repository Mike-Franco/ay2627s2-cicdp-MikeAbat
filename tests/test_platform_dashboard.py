from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import include, path, reverse

from config.urls import urlpatterns as app_urls
from inventory_access.models import Business, BusinessMembership

urlpatterns = list(app_urls)
if not settings.PLATFORM_MFA_PROTOTYPE:
    urlpatterns += [path("platform-admin/dashboard/", include("accounts.platform_dashboard_urls"))]


@override_settings(ROOT_URLCONF=__name__)
class PlatformDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.north = Business.objects.create(name="Northern branch")
        cls.south = Business.objects.create(name="Southern branch", is_active=False)
        cls.manager = get_user_model().objects.create_user(
            email="manager@platform.example.test", display_name="Northern manager", phone="+6512345678",
        )
        staff = get_user_model().objects.create_user(
            email="staff@platform.example.test", display_name="Southern staff",
        )
        BusinessMembership.objects.create(business=cls.north, user=cls.manager, role="manager")
        # Seed the membership while the workspace is active, then suspend it.
        Business.objects.filter(pk=cls.south.pk).update(is_active=True)
        BusinessMembership.objects.create(business=cls.south, user=staff, role="staff")
        Business.objects.filter(pk=cls.south.pk).update(is_active=False)
        get_user_model().objects.create_superuser(email="breakglass@platform.example.test")

    def url(self, name, **kwargs):
        return reverse(f"platform_dashboard:{name}", kwargs=kwargs or None)

    def test_anonymous_and_tenant_requests_are_denied(self):
        self.assertEqual(self.client.get(self.url("overview")).status_code, 404)
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(self.url("users")).status_code, 404)

    @patch("accounts.platform_dashboard.current_platform_admin", return_value=object())
    def test_overview_and_coarse_database_status(self, _authorization):
        response = self.client.get(self.url("overview"))
        self.assertEqual(response.context["metrics"], {
            "business_count": 2, "suspended_count": 1, "manager_count": 1, "staff_count": 1,
        })
        self.assertContains(response, "Database reachable")
        self.assertIn("private", response.headers["Cache-Control"])
        self.assertIn("no-store", response.headers["Cache-Control"])
        with patch("accounts.platform_dashboard.Business.objects.aggregate", side_effect=DatabaseError("private host")):
            unavailable = self.client.get(self.url("overview"))
        self.assertEqual(unavailable.status_code, 503)
        self.assertNotContains(unavailable, "private host", status_code=503)

    @patch("accounts.platform_dashboard.current_platform_admin", return_value=object())
    def test_business_filter_and_details(self, _authorization):
        response = self.client.get(self.url("businesses"), {"status": "inactive", "q": "Southern"})
        self.assertContains(response, self.south.name)
        self.assertNotContains(response, self.north.name)
        detail = self.client.get(self.url("business-detail", business_id=self.north.pk))
        self.assertContains(detail, self.manager.email)
        self.assertNotContains(detail, "+6512345678")
        self.assertEqual(self.client.post(self.url("businesses")).status_code, 405)

    @patch("accounts.platform_dashboard.current_platform_admin", return_value=object())
    def test_user_scope_and_pagination(self, _authorization):
        Business.objects.bulk_create([Business(name=f"Overflow {i}") for i in range(31)])
        response = self.client.get(self.url("businesses"), {"page": 2})
        self.assertEqual(response.context["page"].number, 2)
        users = self.client.get(self.url("users"), {"role": "manager"})
        self.assertContains(users, self.manager.email)
        self.assertNotContains(users, "staff@platform.example.test")
        self.assertNotContains(users, "breakglass@platform.example.test")
        self.assertNotContains(users, "+6512345678")
