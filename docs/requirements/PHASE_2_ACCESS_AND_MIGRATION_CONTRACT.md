# Tory Phase 2 access and migration contract

Status: Proposed for review under TORY-72. Phase 2 starts from the completed CA1 release `v1.2.3` and uses `develop` for integration. The CA1 requirements and evidence remain historical records. This contract supplies the Phase 2 requirements, access policy, threat model, and verification criteria for the linked issues.

## R72-01 Tenant roles and scope

Manager and Staff retain their existing workspace permissions, including assigned-inventory stock operations and exports, Staff invitation workflows, and their current report and activity scopes. Reuse the existing business and inventory authorization selectors, then enforce the same scope inside mutation services and critical PostgreSQL write guards. Scope all lookups by authorized business and assignment before reading the object. Apply equivalent checks to confirmation IDs, submitted selectors, downloads, and media. Ordinary users belong to one business.

Platform Admin is an operator-issued grant on a dedicated account without a tenant membership. Its permitted actions are reading approved business and account metadata, health, and platform audit records, and changing business or ordinary Manager activation state. Stock, financial records, tenant configuration, membership roles, and operator grants are outside dashboard write authority. Retain the emergency operations surface under restricted access and remove routine bypass paths. Compare free or low-cost MFA choices and obtain owner approval before selection under TORY-74.

## R72-02 Suspension and credential lifecycle

Business suspension denies tenant authentication and protected requests, tenant mutations, and private media. Account suspension denies the affected account independently of business status. Capture account and business access versions when establishing a session, compare them on every protected request, and invalidate existing versions on suspension. Reactivation requires a new sign-in even for sessions that were never presented while suspended. Existing CA1 sessions lacking the new version data should sign in again at upgrade.

Suspension behavior implemented under TORY-73.

- Reject issue, resend, and redemption of Staff invitations for a suspended business, checking state inside the transaction. Invalidate pre-suspension links without deleting their records. After reactivation, the authorized Manager issues a fresh invitation with current inventory assignments.
- Return the same generic password reset acknowledgement for suspended users and active or unknown identities. During suspension, suppress delivery and deny redemption. Invalidate pre-suspension links through the account or business access version so reactivation requires a fresh request. Preserve reset and invitation behaviour for active businesses.
- Allow only narrowly scoped scheduled expiry quarantine, committed movement timestamp finalization, and documented operational backups during suspension. Quarantine and finalization preserve integrity of previously committed records. The job identity gains no interactive tenant privileges.

Stock and catalogue services lock the account and take a shared business row lock before completing their membership and assignment checks and locking stock parent rows. A protected HTTP mutation first takes a shared business lock to verify the session's version. Shared business locks coexist. The status update only takes the business row lock and changes its access version. A mutation that has acquired the applicable authorization locks may finish before suspension commits. A mutation that obtains authorization after suspension commits is denied. Invitation transitions lock the recipient identity before changing any pending link. PostgreSQL tests cover both suspension and receipt orders.

## R72-03 Migration and data preservation

Begin with an authorized PostgreSQL snapshot or sanitized restored copy. Run a read-only report of users with more than one membership, including inactive membership rows, and of unsupported membership roles and privileged accounts with tenant memberships. Record counts and review conflicting record IDs in a restricted channel. Stop constraint rollout and consult the owner if conflicts exist. Preserve all historic IDs, actor relationships, audit and stock evidence, and demo records.

Add status and version fields with compatible defaults and deploy checks before enabling status changes. After preflight, enforce role and membership constraints. Check fresh migration and upgrade from a representative CA1 dataset. Verify row counts and stock and audit invariants before and after upgrade. Rehearse restoring the database and media and rolling back the release artifact before enabling signup. A rollback that removes enforcement requires keeping signup disabled and the affected environment restricted until controls are restored.

Run `python manage.py check_phase2_memberships` against the authorized CA1 copy before enabling startup migrations or upgrading the release. The migration repeats the check under table locks and aborts if it finds any conflict. Keep a conflicting CA1 database on its existing schema pending owner-approved resolution. Provisioning a separate operator and changing legacy privileges are separate operations.

## R72-04 Security and release boundaries

| Threat | Control and evidence |
|---|---|
| Cross-tenant and unassigned access | Test two businesses and unassigned same-business users against routes, forms, services, exports and private media. Remove direct reverse-proxy delivery of tenant media once authorized delivery is in place. |
| Privilege escalation or operator lockout | Test tenant and public signup denial of platform roles, MFA enforcement, operator revocation and emergency recovery. Isolate privileged access from ordinary workspace authorization. |
| Unattributed state changes | Change state and insert an append-only audit record atomically. Include actor, action, stable target, timestamp, reason and minimal before/after state. Verify database denial of edits or deletes by the runtime role. |
| Stale sessions and concurrent writes | Test account and tenant suspension, existing sessions before and after reactivation, concurrent stock/vetting operations, and pending link invalidation. |
| Signup abuse and replay | Keep signup disabled. Under TORY-77, propose policy and low-cost delivery options for approval. Verify generic responses, shared rate limits, purpose-specific expiring single-use links, transaction rollback and protected credential establishment. Preserve the 15-character password minimum and reserve the demo namespace. |
| Failed release or restore | Prove staging workflows, backups and restore, protected mail delivery, MFA, rollback and current CI gates. Record owner approval before enabling signup on a live site. |

## Verification and Jira traceability

| Requirement | Jira evidence |
|---|---|
| R72-01 | TORY-73 authorization and media tests, TORY-74 operator and MFA tests, TORY-76 platform directory and UI checks |
| R72-02 | TORY-73 PostgreSQL migration, suspension races and link/session regression tests, TORY-75 status transition and audit tests |
| R72-03 | TORY-73 read-only preflight and CA1 upgrade evidence, TORY-79 backup, restore and rollback rehearsal |
| R72-04 | TORY-74 to TORY-79 feature-specific and release evidence, with existing security, Django/PostgreSQL, coverage and browser gates |

References: [CA1 role matrix](ROLE_PERMISSION_MATRIX.md), [CA1 traceability matrix](REQUIREMENTS_TRACEABILITY_MATRIX.md), [architecture](../design/ARCHITECTURE.md), [ERD](../design/ERD.md), and [deployment](../design/DEPLOYMENT.md).
