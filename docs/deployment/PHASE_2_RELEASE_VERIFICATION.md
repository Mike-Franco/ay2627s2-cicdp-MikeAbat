# Phase 2 release verification

[TORY-79](https://mikefrancoabat.atlassian.net/browse/TORY-79) tracks release readiness and the owner decision to enable registration.

## Local rehearsal evidence

The rehearsal started from the CA1 [v1.2.3 application](https://github.com/Mike-Franco/ay2627s2-cicdp-MikeAbat/tree/v1.2.3) at `6bdcf13` and upgraded to the Phase 2 foundation at `01ba683`. It used native PostgreSQL 18.6 with `track_commit_timestamp=on` and Python 3.13. The laptop workspace database and all live environments were outside the rehearsal.

| Check | Result |
| --- | --- |
| Create the CA1 fixture | Migrated a disposable database with CA1 code. Seeded the demo, then added a second tenant with an ordinary Manager, assigned inventory, stock receipt and WebP avatar. |
| Preflight | Ran `check_phase2_memberships` in a PostgreSQL read-only session. The synthetic fixture returned zero multi-business users, unsupported roles and privileged tenant users. The focused suite also verified that migration stops when a legacy Manager has Django administrative privileges. |
| Back up and restore | Created a PostgreSQL custom-format dump and a separate media archive. Restored both into fresh disposable targets. All compared CA1 rows and relationships matched, and the WebP bytes matched by checksum. |
| CA1 recovery smoke | Ran CA1 code against the restored pair. Health, Manager sign-in, dashboard, stock balance and the restored avatar passed. The isolated restore and application smoke took 4.56 seconds. This excludes VM provisioning, an image pull, DNS and TLS. |
| Phase 2 forward migration | Applied the foundation migrations to the synthetic CA1 source. All compared CA1 rows and relationships matched. Migration consistency, Manager sign-in, dashboard and stock balance passed. |
| Private media | The upgraded application served the avatar to its owner. Anonymous and foreign-tenant requests were denied, and the retired public media URL returned 404. |
| Image-only rollback compatibility | CA1 failed to insert a Business against the upgraded schema. PostgreSQL returned SQLSTATE `23502` for `inventory_access_business.access_version`. The compatibility probe ran only on the disposable upgraded database. |
| Regression | All 59 focused tests passed, covering migration, tenant access and suspension, media, operator grant boundaries, emergency recovery, backup guards and the Chromium virtual WebAuthn ceremony. |

The comparison covered 12 tables with three accounts, two businesses, three memberships, three inventories, five assignments, 16 catalogue products and links, 17 receipt batches and receipt audit rows, 56 stock-outs and demand audit rows, and 208 demand coverage events. The snapshots excluded password hashes and login timestamps. The media fixture used one WebP avatar. This verifies an upgrade of synthetic CA1 data on the stated foundation commit. A permitted representative copy is needed before release, especially for datasets with reported legacy Manager conflicts.

The Docker Desktop daemon was unavailable on the laptop. The foundation commit had successful [Django/PostgreSQL](https://github.com/Mike-Franco/ay2627s2-cicdp-MikeAbat/actions/runs/50660348671), [Security](https://github.com/Mike-Franco/ay2627s2-cicdp-MikeAbat/actions/runs/50660348723), [Docker](https://github.com/Mike-Franco/ay2627s2-cicdp-MikeAbat/actions/runs/50660348837) and [Documentation](https://github.com/Mike-Franco/ay2627s2-cicdp-MikeAbat/actions/runs/50660348704) workflows. Re-run the release gates on the final integrated commit.

## Before staging promotion

1. Obtain an authorized representative CA1 copy. Restore database and paired media backups to isolated targets, run the membership preflight, and pause schema rollout when it reports a conflict. Preserve existing Manager flags and historical rows pending the owner's decision.
2. Record the source and target revision, migration plan and aggregate database and media comparisons. Run fresh install and upgrade tests. Check stock balances, audit identities and history, invitations, resets, exports, reports, and scheduled integrity jobs. Run the existing browser, security, documentation, Docker and 90% coverage gates.
3. On the approved HTTPS operator origin, verify operator-only enrollment, a fresh WebAuthn challenge, expiry and revocation. Rehearse emergency recovery on a separate identity before retiring any legacy access. Verify the trust boundary and permissions of `/ops-admin/`.
4. Prove Platform Admin authorization, transition concurrency, transactional audit history and its read-only presentation on the integrated revision. Confirm that the actual web runtime database role can read and append audit records and lacks ownership or permissions to alter, remove or truncate them. The current staging Compose configuration passes the bootstrap PostgreSQL credentials to the web service. A PostgreSQL trigger denying ordinary updates and deletes does not establish that this identity meets the release requirement.
5. Verify mail delivery on the approved provider, including retry and failed delivery, registration abuse limits, single-use links, atomic verification and first-inventory onboarding. Keep public registration disabled until the owner signs off.
6. Test backup age monitoring, scheduled job monitoring, and restore of both artifacts under the actual staging configuration. Record elapsed time, maximum acceptable downtime, and the recoverable point in time. Protect archives and verify they can be recovered off the staging VM.

## Rollback across the CA1 boundary

Use a forward fix where possible so Phase 2 writes and audit evidence remain available. The [staging image rollback command](STAGING_VM.md) starts the previous image against the current database. The local compatibility result above shows that this is insufficient after the tested Phase 2 schema change. The current restore command restarts the current web service, which normally applies migrations on start. An older archive restored under the Phase 2 image can therefore be upgraded again.

Before promoting this schema change, rehearse a coordinated recovery with the operator and owner. Keep the site in maintenance and stop writes and scheduled tasks. Secure a safety backup of the post-upgrade data. Select the exact CA1 image and configuration with the verified pre-upgrade database dump and matching media archive. Rehearse re-pointing the earlier application to those restored targets, then verify health, tenant logins, inventory reads and writes, and media. Keep registration disabled and the environment restricted while Phase 2 controls are absent.

A pre-upgrade restore loses writes accepted after that backup. Reconcile them using the safety copy under an approved recovery plan. The release owner needs to approve the restore point and acceptable loss and downtime before the cutover. Staging rehearsal, production recovery time, the integrated release checks and go-live approval remain outstanding.
