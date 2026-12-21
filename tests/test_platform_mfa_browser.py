import os
from io import StringIO
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command

from inventory_access.models import Business


@skipUnless(
    settings.PLATFORM_MFA_PROTOTYPE and os.environ.get("TORY_TEST_PLATFORM_BROWSER") == "true",
    "The local WebAuthn browser test is opt-in.",
)
class PlatformMFABrowserTests(StaticLiveServerTestCase):
    def test_real_registration_and_sign_in_with_virtual_security_key(self):
        from playwright.sync_api import expect, sync_playwright

        email = "browser-operator@example.test"
        password = "browser-test-operator-passphrase"
        output = StringIO()
        call_command("platform_admin", "provision", email=email, stdout=StringIO())
        with patch("accounts.management.commands.platform_admin.ask_operator_password", return_value=password):
            call_command("platform_admin", "enroll", email=email, stdout=output)
        code = output.getvalue().strip()
        Business.objects.create(name="Browser verification business with a long name")

        with sync_playwright() as playwright:
            options = {}
            channel = os.environ.get("TORY_TEST_CHROMIUM_CHANNEL")
            if channel:
                options["channel"] = channel
            browser = playwright.chromium.launch(**options)
            try:
                context = browser.new_context()
                page = context.new_page()
                cdp = context.new_cdp_session(page)
                cdp.send("WebAuthn.enable")
                cdp.send("WebAuthn.addVirtualAuthenticator", {"options": {
                    "protocol": "ctap2", "transport": "usb", "hasResidentKey": True,
                    "hasUserVerification": True, "isUserVerified": True, "automaticPresenceSimulation": True,
                }})

                page.goto(f"{self.live_server_url}/platform-admin/enroll/", wait_until="domcontentloaded")
                page.get_by_label("Operator email").fill(email)
                page.get_by_label("Enrollment code").fill(code)
                page.get_by_role("button", name="Continue", exact=True).click()
                expect(page.get_by_role("heading", name="Register your security key")).to_be_visible()
                page.get_by_role("button", name="Continue with security key").click()
                expect(page.get_by_role("heading", name="Platform Admin sign-in")).to_be_visible(timeout=15000)

                page.get_by_label("Operator email").fill(email)
                page.get_by_label("Password", exact=True).fill(password)
                page.get_by_role("button", name="Continue", exact=True).click()
                expect(page.get_by_role("heading", name="Verify your security key")).to_be_visible()
                page.get_by_role("button", name="Continue with security key").click()
                expect(page.get_by_role("heading", name="Platform Admin access verified")).to_be_visible(timeout=15000)

                dashboard = page.get_by_role("link", name="Open Platform Admin dashboard")
                dashboard.focus()
                page.keyboard.press("Enter")
                expect(page.get_by_role("heading", name="Overview")).to_be_visible()
                for width in (390, 768, 1280):
                    page.set_viewport_size({"width": width, "height": 800})
                    self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                page.get_by_role("navigation", name="Platform administration").get_by_role(
                    "link", name="Businesses", exact=True,
                ).click()
                expect(page.get_by_role("link", name="Browser verification business with a long name")).to_be_visible()
                for theme in ("dark", "light"):
                    page.locator(f"button[data-set-theme='{theme}']").click()
                    expect(page.locator("html")).to_have_attribute("data-theme", theme)
                page.get_by_role("link", name="Browser verification business with a long name").click()
                page.get_by_role("link", name="Suspend business").click()
                page.get_by_label("Reason").fill("Approved browser fixture suspension")
                page.get_by_label("I confirm this access change").check()
                page.get_by_role("button", name="Suspend access").click()
                expect(page.get_by_role("heading", name="Access status updated")).to_be_visible()
                page.get_by_role("link", name="View audit history").click()
                expect(page.get_by_role("cell", name="Approved browser fixture suspension", exact=True)).to_be_visible()
                page.get_by_role("button", name="Sign out").click()
                expect(page.get_by_role("heading", name="Platform Admin sign-in")).to_be_visible()
            finally:
                browser.close()
