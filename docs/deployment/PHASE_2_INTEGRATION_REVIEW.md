# Phase 2 integration review

The integration branch collects the outstanding changes that can be tested locally. The production HTTPS operator path, rollout decisions and public signup remain outside this review.

| Jira | Implemented or verified | Evidence and remaining acceptance criteria |
| --- | --- | --- |
| TORY-71 | Preserved the CA1 baseline and integrated the approved development slices. | Staging evidence and go-live approval remain open. |
| TORY-72 | Reconciled the implemented access rules with the Phase 2 requirements. | [Tenant access verification](../requirements/PHASE_2_TENANT_VERIFICATION.md). The complete access contract still needs owner sign-off. |
| TORY-73 | Verified scheduled commit-time finalization while a tenant is suspended. | PostgreSQL tested repeat execution and preservation of stock balances. Run preflight against an authorized release dataset before applying the upgrade. |
| TORY-74 | Centralized proof-bound operator authorization and rechecked freshness after lock acquisition. Prepared emergency recovery and cutover procedures. | [Emergency access cutover](EMERGENCY_ACCESS_CUTOVER.md). Approval of the production HTTPS design, recovery rehearsal and permission cutover remain open. |
| TORY-75 | Added versioned confirmation, mandatory reasons, atomic business and Manager transitions, and immutable audit events. | [Platform status actions](PLATFORM_STATUS_ACTIONS.md). Tested denial, concurrent submission, stale proofs and rollback on PostgreSQL. Verify the deployed web role has limited audit privileges. |
| TORY-76 | Added overview and directories with filter and pagination controls, linked status actions, and read-only audit history. | Chromium tested WebAuthn, keyboard activation, mobile/tablet/desktop widths, both themes, a status update and its audit receipt. Production access depends on TORY-74. |
| TORY-77 | Proposed verification, abuse limits, pending retention and mail failure behavior. | [Registration and onboarding proposal](../requirements/PHASE_2_REGISTRATION_AND_ONBOARDING.md). Implementation awaits approval of the policy. |
| TORY-78 | Defined the first-inventory flow through the existing audited inventory service. | Implementation follows verified Manager signup. |
| TORY-79 | Rehearsed CA1 upgrade, database and media restore, and recovery smoke on a synthetic two-tenant dataset. | [Release verification](PHASE_2_RELEASE_VERIFICATION.md). Image-only rollback across the CA1 schema boundary failed. Staging rehearsal, a least-privilege runtime role and owner release approval remain open. |

## Review sequence

| PR title | Scope |
| --- | --- |
| TORY-72 and TORY-73 — Reconcile the tenant access contract and scheduled integrity evidence | Review the preserved CA1 boundaries and the suspended-tenant finalization regression. |
| TORY-74 — Bind Platform Admin actions to fresh WebAuthn proof | Review authorization, expiry after row locks and the cutover runbook. |
| TORY-75 — Require confirmation and audit for access changes | Review the version check, transaction, PostgreSQL guards and concurrency tests. |
| TORY-76 — Add the Platform Admin dashboard and audit history | Review safe directory projections, filters, layout and action links. |
| TORY-77 and TORY-78 — Propose verification policy and first-inventory flow | Decide the limits, delivery method and onboarding gates before implementation. |
| TORY-79 — Rehearse CA1 upgrade, restore and rollback | Review the fixture evidence and the remaining release gates. |

## Local manual checks

1. Use an isolated database and the opt-in [Platform Admin enrollment procedure](PLATFORM_ADMIN_ACCESS.md). Create sample businesses and ordinary Managers in that database.
2. Sign in through `http://localhost:8000/platform-admin/login/` using the dedicated operator password and WebAuthn. Open the dashboard and filter the Businesses and Users directories. Check the layout and theme controls at narrow and wide widths.
3. Open a sample business and choose **Suspend business**. Submit the confirmation and an operational reason. Check that the receipt links to one audit entry. Reopen the test business and reactivate it. Repeat the sequence for an ordinary Manager.
4. Sign in as the sample Manager in a separate browser session before suspension. Check that suspension denies access and a new sign-in is required after reactivation. Try the operator URL from a tenant session and check that access is denied.
5. Revoke the disposable operator grant and confirm the old operator session loses dashboard access. Run the [upgrade and recovery rehearsal](PHASE_2_RELEASE_VERIFICATION.md) on disposable database and media targets before considering rollout.
