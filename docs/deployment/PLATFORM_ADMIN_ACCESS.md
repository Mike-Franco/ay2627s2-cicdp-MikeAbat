# Platform Admin access prototype

TORY-74 separates a Platform Admin grant from the Manager and Staff roles and from the local emergency superuser. An authorized shell operator provisions the dedicated account. PostgreSQL prevents tenant membership and Django administrative privileges from sharing that account. The ordinary sign-in and password reset routes deny Platform Admin accounts.

## MFA decision

The owner approved a local django-allauth WebAuthn prototype. The prototype requires both the operator password and WebAuthn with user verification. It uses the existing Django deployment and the allauth WebAuthn implementation. The installed library is pinned because the prototype calls its WebAuthn ceremony helpers directly.

| Option | Operating cost and deployment fit | Phishing resistance and recovery |
| --- | --- | --- |
| django-allauth with WebAuthn | MIT-licensed in the current application. Budget for operator security keys and maintenance of the library. | Require WebAuthn with user verification. The prototype uses operator-controlled enrollment. A production recovery policy still needs verification. [WebAuthn documentation](https://docs.allauth.org/en/latest/mfa/webauthn.html) |
| Cloudflare Access | Free plan covers up to 50 users. Requires a Cloudflare Access application and an identity provider. For an operator origin, restrict direct ingress and validate Access tokens at the origin. | Use an application policy that requires a security key. Establish a separate recovery path for lost access to the provider or Access account. [Pricing](https://www.cloudflare.com/plans/zero-trust-services/) · [MFA policies](https://developers.cloudflare.com/cloudflare-one/access-controls/policies/mfa-requirements/) |
| Self-hosted authentik via OIDC | Self-hosting adds service, database, backup and update duties. Tory would need to bind the approved OIDC identity to its local grant. | Require a WebAuthn validation stage. Rehearse provider recovery and prove that provider revocation ends Tory access. [OIDC](https://docs.goauthentik.io/add-secure-apps/providers/oauth2/) · [WebAuthn](https://docs.goauthentik.io/add-secure-apps/flows-stages/stages/authenticator_webauthn/) |

Manually entered one-time codes do not provide phishing resistance. The enrollment code in this prototype authorizes only registration of the first key and is unavailable for routine sign-in. [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html#phishresist)

## Local verification

Use a disposable PostgreSQL database and a dedicated local operator email. Install the development requirements. With the normal Tory environment loaded, enable `DJANGO_PLATFORM_MFA_PROTOTYPE=true`, run migrations against the disposable database, and start the development server on loopback. In the browser use `http://localhost:8000`, which the prototype uses as its WebAuthn origin.

1. Run `python manage.py platform_admin provision --email operator@example.test`. The account begins inactive with an unusable password.
2. Run `python manage.py platform_admin enroll --email operator@example.test`. Enter the operator password at the hidden prompts. Treat the returned enrollment code as a credential. It expires after ten minutes and is consumed when enrollment starts.
3. Open `/platform-admin/enroll/` and enroll the first key. Complete the sign-in at `/platform-admin/login/` with the password and key. The verification page is read-only and the session expires after five minutes. A new sign-in requires a fresh WebAuthn challenge.
4. Run `python manage.py platform_admin revoke --email operator@example.test`. Reload the verification page and confirm Tory asks for sign-in. The grant remains available for audit and its account becomes inactive.

Run `python manage.py test tests.test_platform_mfa` with the prototype flag to verify access, enrollment, revocation, expiry and the denied tenant and emergency paths. The local browser test additionally uses a Chromium virtual WebAuthn authenticator. Install Playwright and Chromium, or set `TORY_TEST_CHROMIUM_CHANNEL=chrome` for an installed Chrome. Set `TORY_TEST_PLATFORM_BROWSER=true` and run `python manage.py test tests.test_platform_mfa_browser`.

The prototype enables only local verification. Production rollout requires an approved enrollment and recovery procedure, verification on the intended HTTPS origin, and an [approved emergency access cutover](EMERGENCY_ACCESS_CUTOVER.md). The local emergency recovery procedure is documented separately in [Local emergency operator recovery](LOCAL_EMERGENCY_OPERATOR.md). TORY-75 owns privileged status changes and their audit records.
