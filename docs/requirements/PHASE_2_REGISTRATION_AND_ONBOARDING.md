# Verified Manager registration and first inventory

[TORY-77](https://mikefrancoabat.atlassian.net/browse/TORY-77) and [TORY-78](https://mikefrancoabat.atlassian.net/browse/TORY-78) extend the [Phase 2 access contract](PHASE_2_ACCESS_AND_MIGRATION_CONTRACT.md). This proposal is ready for owner review. Public signup stays disabled until the owner separately approves release.

## Proposed policy

| Decision | Recommendation | Trade-off |
| --- | --- | --- |
| Link lifetime | A Manager verification link is purpose-specific, single-use and valid for 30 minutes. A new accepted request supersedes the previous link. | A shorter validity window limits exposure and can require resending after delayed mail. |
| Resend and throttling | Enforce a 60-second resend delay, three requests per normalized email and 20 per client IP in a rolling hour. PostgreSQL coordinates each limit across workers. Return the same acknowledgement for existing accounts, valid Staff invite recipients, throttled requests and eligible recipients. | Per-IP limits can affect shared networks. Keep address and IP limits separate and review anonymized counters before adjusting them. |
| Pending data | Expire and purge unverified signup records after 24 hours from creation. A replacement link cannot extend the pending record beyond that cutoff. Store the normalized address and a link digest for delivery and validation. Set name, business name and password only at verified completion. | The recipient enters workspace details after opening the email. Pending records carry less personal information and no password material. |
| Credential setup | The verified recipient chooses and confirms a password with the existing Django validators and a 15-character minimum. Set the new Manager password in the same transaction that consumes verification and provisions the workspace. | A recipient who abandons setup can resume before the link expires or request a fresh link. |
| Delivery and failure | Reuse configured authenticated SMTP and a verified From address. Send after commit with a bounded timeout and background capacity. Keep public responses generic on mail failures. The recipient can request a replacement under the same limits. | Provider acceptance can be ambiguous. Avoid automatic app retries carrying the token and report aggregate delivery failures for operations. |

## Email provider choice

| Option | Benefits | Cost and constraints |
| --- | --- | --- |
| Existing organization SMTP | Reuses Tory's deployed email settings, secrets and sender identity. A locmem backend can verify local delivery without external mail. | Confirm the provider permits transactional verification mail, supports TLS, and has sufficient quotas and visibility into failures. |
| Resend SMTP | Reuses Django's SMTP backend and keeps a provider SDK out of Tory. Suitable as a low-volume alternative when organization SMTP is unavailable. | Adds a provider account, API credential and verified sending domain. Check current quotas and verify deliverability before selecting it. [SMTP setup](https://resend.com/docs/send-with-smtp) · [Pricing](https://resend.com/pricing) |

Use the existing SMTP adapter pattern and keep signup mail on its own purpose. Generate links using an explicitly trusted HTTPS origin. Use a URL fragment for the raw token and a CSRF-protected POST to send it to Tory. Use no-store and no-referrer responses, omit the token from operational logs, and disable provider link tracking for these messages. A verification GET should display the form without consuming the link.

## Provisioning and Staff invitations

- Keep pending signup state and its time-limited throttling data separate from permanent accounts. Use the existing email normalization and database uniqueness constraint for users.
- Share the existing Staff invitation identity lock for the same normalized email. Acquire it before examining or changing a pending invitation or a registration token. During verified completion recheck account existence, eligibility, link status, expiry, and Staff invitation state within the transaction.
- A current Staff invitation stays usable for its intended recipient and takes precedence over Manager registration. An expired invitation or one invalidated by business status should leave its historical record. Block a registration request and redemption on a current invitation without exposing the reason.
- Provision one ordinary Manager, one business, and one active Manager membership atomically. Set privilege flags server-side. Keep display names and ordinary business names non-unique. Reserve the demo business name case-insensitively and reserve the `tory-demo.test` email namespace.
- After successful verification, direct the new Manager to normal sign-in. Keep only the minimum successful provisioning reference needed for first-inventory eligibility. Discard the digest and pending signup data.

## First inventory

Use the verified provisioning reference and authenticated Manager membership to identify the new workspace. Resolve the business on the server. Require an active account, active Manager membership, active business and zero inventories. Send existing Managers through the standard inventory flow.

Reuse `inventory_access.inventory_changes.create_inventory` for creation, assignment and the inventory audit event. Recheck zero inventories under the same Manager and business lock scope used for inventory creation. Concurrent submissions should create one first inventory. Afterward, take the Manager to normal inventory navigation. Keep Staff denied and take the authorized workspace from the session on each request.

## Verification plan

| Issue | Evidence to collect |
| --- | --- |
| TORY-77 delivery | Generic responses for eligible, ineligible, throttled and failed attempts. One HTTPS message after commit. Test provider failure, resend, superseded and expired tokens, exact limits, and no real outbound mail in automated tests. |
| TORY-77 identity | Staff invitation issuance and redemption before or during signup. Case variants, one committed workspace across concurrent redemptions, rollback on account, business or membership failure, duplicate display names, reserved demo namespace, and unchanged reset behavior. |
| TORY-77 credentials | A GET and mail scanner cannot consume a token. Latest valid token allows its recipient to set a conforming password. Failed validation preserves valid setup for correction. Replayed, expired, malformed or cross-purpose tokens never create accounts. Disabled signup denies direct endpoints. |
| TORY-78 lifecycle | First inventory, active assignment and one audit event commit together. A concurrent duplicate cannot create a second first inventory. Inactive users, Staff, suspended tenants and foreign IDs are denied. Existing Manager inventory creation remains available. |
| TORY-77 and TORY-78 browser | Use verification mail from the local test backend, sign in as the verified Manager, create the inventory, and open it in normal navigation. Exercise keyboard focus, field errors, small and large viewports, and both themes. |
