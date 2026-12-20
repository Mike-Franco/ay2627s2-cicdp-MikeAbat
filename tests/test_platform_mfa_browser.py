import os
from io import StringIO
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.management import call_command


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

                page.get_by_role("button", name="Sign out").click()
                expect(page.get_by_role("heading", name="Platform Admin sign-in")).to_be_visible()
            finally:
                browser.close()
