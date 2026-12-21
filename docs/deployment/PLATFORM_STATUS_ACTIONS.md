# Audited Platform Admin status changes

TORY-75 provides Platform Admin controls for business access and ordinary Manager account access. The local prototype uses the existing dedicated operator session. Protected forms require a live WebAuthn proof, CSRF protection, confirmation, and an operational reason of up to 500 characters.

- Suspending a business blocks tenant access and writes through the existing tenant safeguards.
- Suspending a Manager changes only the ordinary account’s active status. The Manager’s role, membership, assignments and privileges are preserved.
- Reactivation uses the existing access-version triggers. Sessions issued before suspension remain revoked.
- A confirmation is tied to the target’s access version. A duplicate or stale confirmation leaves the target and audit history unchanged.
- Each committed state change appends one PostgreSQL audit record with the operator grant, action, target type and ID, time, reason, and previous and new active values. A failed audit insert rolls back the state change. PostgreSQL rejects updates and deletes on audit rows.

## Local verification

Use a disposable PostgreSQL database and the localhost [Platform Admin prototype](PLATFORM_ADMIN_ACCESS.md). Open the status action from a business or Manager record. Check the target, enter an operational reason and confirm. Verify that the receipt identifies the audit event. Repeat the submission and verify that it produces a conflict with no additional audit event. Open another tenant session and verify it cannot reach the same operation.

The focused test module is `tests.test_platform_actions` with `DJANGO_PLATFORM_MFA_PROTOTYPE=true`. It covers authorization, proof expiry while waiting, CSRF, immutable audit rows, rollback and concurrent duplicate submissions. Production database ownership and access separation are part of the release rehearsal.
