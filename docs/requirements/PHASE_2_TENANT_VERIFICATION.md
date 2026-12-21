# Tory Phase 2 tenant access verification

Baseline `01ba683` incorporates PRs #131 through #134. The Phase 2 access contract defines the expected access boundaries. The TORY-73 implementation and PostgreSQL tests supply the evidence below.

| Requirement | Evidence | Open work |
| --- | --- | --- |
| TORY-72 role and access contract | The [Phase 2 contract](PHASE_2_ACCESS_AND_MIGRATION_CONTRACT.md) describes tenant roles, platform scope, suspension, private media, migration gates and threat controls. | Owner sign-off on the full contract and production operator recovery policy. |
| TORY-73 scoped interactive access | Authorized inventory selectors require business membership and assignment. PostgreSQL guards protect stock and catalogue writes. `test_tenant_suspension` covers exports, stale sessions and both receipt and suspension lock orders. | Repeat the integrated checks with the new status controls. |
| TORY-73 session, invitation and reset lifecycle | Account and business access versions prevent old sessions and links from working after reactivation. `test_tenant_suspension` covers expiration after status changes and fresh link issuance. | Exercise admin-driven state changes in TORY-75. |
| TORY-73 media | `test_private_media` checks assignment scope, anonymous and cross-tenant denial, and denial on expired or suspended sessions. The old public media path is retired. | Verify authorized delivery through the intended staging proxy. |
| TORY-73 permitted scheduled work | `test_expiry_quarantine` covers scheduled quarantine. `test_tenant_scheduled_integrity` covers commit-time finalization during suspension and verifies that replay leaves stock and attribution stable. | Verify the scheduled jobs and backup monitor on the intended staging environment. |
| TORY-73 CA1 migration | `check_phase2_memberships` reports conflicts before schema changes. The migration rejects conflicts under PostgreSQL locks, and `test_tenant_upgrade` verifies preserved records on a clean upgrade. | Run preflight on the authorized release dataset and exercise schema-compatible rollback. Hold any conflicting database on its existing release pending owner resolution. |

A read-only laptop audit found PostgreSQL 18.6 with commit-time tracking enabled, zero memberships and zero active standalone emergency operators. Membership preflight reported zero conflicts. The persistent database still has six pending Phase 2 migrations at this baseline. The empty laptop database is useful for configuration verification. A disposable CA1 fixture supplies the separate record-preservation test case.

The earlier CA1 database documented in Jira still needs an owner decision for one legacy privileged Manager membership. Start any privilege transition by proving a dedicated replacement and its recovery procedure. Keep the Manager identity, business membership and historical attribution intact.
