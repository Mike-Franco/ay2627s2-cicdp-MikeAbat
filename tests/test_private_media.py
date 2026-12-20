"""TORY-73 private picture access tests."""

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.sessions import ACTIVE_KEY, CREATED_KEY, IDLE_SECONDS
from inventory_access.models import Business, BusinessMembership, Inventory, InventoryAssignment

from .test_media_uploads import image_bytes


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class PrivatePictureTests(TestCase):
    def setUp(self):
        self.business = Business.objects.create(name="Workspace")
        self.other = Business.objects.create(name="Another workspace")
        self.inventory = Inventory.objects.create(business=self.business, name="Assigned")
        self.inventory.picture = default_storage.save("inventories/assigned.webp", ContentFile(image_bytes("WEBP")))
        self.inventory.save(update_fields=["picture"])
        self.manager = self.add_user("manager", self.business, role=BusinessMembership.Role.MANAGER, assigned=True)
        self.staff = self.add_user("staff", self.business, assigned=True)
        self.unassigned = self.add_user("unassigned", self.business)
        self.foreign = self.add_user("foreign", self.other)
        self.staff.photo = default_storage.save("avatars/staff.webp", ContentFile(image_bytes("WEBP")))
        self.staff.save(update_fields=["photo"])

    def add_user(self, label, business, *, role=BusinessMembership.Role.STAFF, assigned=False):
        user = get_user_model().objects.create_user(email=f"{label}@example.test")
        membership = BusinessMembership.objects.create(user=user, business=business, role=role)
        if assigned:
            InventoryAssignment.objects.create(membership=membership, inventory=self.inventory)
        return user

    def sign_in(self, user):
        self.client.force_login(user)
        session = self.client.session
        session[CREATED_KEY] = session[ACTIVE_KEY] = timezone.now().timestamp()
        session.save()

    def assert_picture(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "image/webp")
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn("private", response.headers["Cache-Control"])
        self.assertIn("sandbox", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(response.streaming_content), image_bytes("WEBP"))

    def test_inventory_picture_requires_current_assignment(self):
        url = self.inventory.picture.url
        self.assertEqual(self.client.get(url).status_code, 404)
        for user in (self.foreign, self.unassigned):
            self.sign_in(user)
            self.assertEqual(self.client.get(url).status_code, 404)
        self.sign_in(self.staff)
        self.assert_picture(url)
        self.inventory.is_active = False
        self.inventory.save(update_fields=["is_active"])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.sign_in(self.manager)
        self.assert_picture(url)

    def test_avatar_allows_owner_and_authorized_peer_only(self):
        url = self.staff.photo.url
        for user in (self.foreign, self.unassigned):
            self.sign_in(user)
            self.assertEqual(self.client.get(url).status_code, 404)
        for user in (self.staff, self.manager):
            self.sign_in(user)
            self.assert_picture(url)

    def test_old_path_and_orphaned_files_are_unavailable(self):
        self.sign_in(self.staff)
        self.assertEqual(self.client.get("/media/avatars/staff.webp").status_code, 404)
        name = default_storage.save("avatars/orphan.webp", ContentFile(image_bytes("WEBP")))
        url = reverse("private-picture", kwargs={"folder": "avatars", "filename": name.split("/")[-1]})
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_photo_requests_revalidate_idle_expiry_without_refreshing_it(self):
        self.sign_in(self.staff)
        prior_activity = self.client.session[ACTIVE_KEY]
        self.assert_picture(self.staff.photo.url)
        self.assertEqual(self.client.session[ACTIVE_KEY], prior_activity)
        session = self.client.session
        session[ACTIVE_KEY] -= IDLE_SECONDS
        session.save()
        self.assertEqual(self.client.get(self.staff.photo.url).status_code, 404)

    def test_active_manager_can_see_team_avatar_from_inventory_access_editor(self):
        other_inventory = Inventory.objects.create(business=self.business, name="Another inventory")
        InventoryAssignment.objects.create(
            membership=self.unassigned.business_memberships.get(), inventory=other_inventory,
        )
        self.unassigned.photo = default_storage.save("avatars/editor.webp", ContentFile(image_bytes("WEBP")))
        self.unassigned.save(update_fields=["photo"])
        self.sign_in(self.manager)
        self.assert_picture(self.unassigned.photo.url)
        self.sign_in(self.staff)
        self.assertEqual(self.client.get(self.unassigned.photo.url).status_code, 404)

    def test_missing_file_is_not_served_even_when_inventory_is_in_scope(self):
        self.inventory.picture = "inventories/missing.webp"
        self.inventory.save(update_fields=["picture"])
        self.sign_in(self.staff)
        self.assertEqual(self.client.get(self.inventory.picture.url).status_code, 404)


    def test_business_suspension_denies_private_media_and_revokes_the_old_session(self):
        self.sign_in(self.staff)
        self.assert_picture(self.inventory.picture.url)
        Business.objects.filter(pk=self.business.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.inventory.picture.url).status_code, 404)
        Business.objects.filter(pk=self.business.pk).update(is_active=True)
        self.assertEqual(self.client.get(self.staff.photo.url).status_code, 404)
        fresh_user = get_user_model().objects.get(pk=self.staff.pk)
        self.sign_in(fresh_user)
        self.assert_picture(fresh_user.photo.url)
