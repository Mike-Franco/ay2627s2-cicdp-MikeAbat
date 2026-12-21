# TORY-74 emergency access cutover

Use this runbook to prepare and rehearse the separation of routine Platform Admin access, tenant access and emergency operations access. The current release contains a localhost WebAuthn prototype and a local emergency recovery command. Production HTTPS authorization and ingress restrictions are still open. This runbook records the gates for that work.

## Verify the current boundaries

| Path | Implemented boundary | Evidence still needed |
| --- | --- | --- |
| Routine Platform Admin | The local prototype requires an operator password and WebAuthn. The shared authorization check binds the current dedicated grant, active account, access version and WebAuthn key to a fresh server-side proof. | A guarded environment on the intended HTTPS origin and a rehearsal using the approved ingress, enrollment and recovery procedure. |
| Tenant account | Managers and Staff retain their tenant sign-in, invitation and password reset paths. Database guards enforce separation between a tenant membership and a Platform Admin grant or Django privileges. | An authorized copy of any historical database with membership conflicts and an owner decision before upgrading it. |
| Emergency operator | The standalone Django emergency superuser is separate from a Platform Admin and tenant account. Its recovery command supports development and test environments with loopback PostgreSQL. | A production recovery mechanism, restricted ingress for `/ops-admin/`, and verification that routine operators cannot use its tenant mutation screens. |

The current Django operations site mounts `/ops-admin/` and authorizes active Django superusers. Its business, inventory, membership and inventory-assignment screens include mutable operations. A production cutover needs verified restrictions on that surface in addition to the Platform Admin grant checks.

## Prepare the rehearsal

1. Ask the owner to approve the exact operator HTTPS origin, who can reach it, the method for recovering a routine operator, and the named emergency custodians. Record the approval and configured origin in the restricted change record. Keep the localhost proof as rehearsal evidence and record production approval separately.
2. Inventory operator account types, privileges and tenant memberships on an authorized restored copy. Use `manage.py check_phase2_memberships` to report legacy conflicts. Verify that the intended emergency account exists. The separate laptop database had no active standalone emergency operator at the baseline audit, so an earlier machine's account provides no evidence of access.
3. Establish separate identities for the tenant Manager, routine Platform Admin and emergency operator. The emergency operator requires no tenant membership or Platform Admin grant. Keep passwords, enrollment codes, spare security keys and backup credentials in the authorized vault or approved recovery custody, as appropriate.
4. Capture the running image and schema versions and the proposed rollback target. Verify a backup and restore using the [staging backup procedures](STAGING_VM.md#backups-nfr-008) on a disposable restored database. Prove that the rollback image and schema work together before opening a cutover window. Keep the affected database on its current release when preflight finds any conflict. Record the owner decision for preserving the original account, membership and attribution before proceeding.
5. Use disposable accounts and databases for the first drill. Follow [local emergency operator recovery](LOCAL_EMERGENCY_OPERATOR.md) for the local password recovery check and [Platform Admin access verification](PLATFORM_ADMIN_ACCESS.md#local-verification) for the local WebAuthn check. Plan a separate protected HTTPS rehearsal after the production-capable implementation, staging credentials and ingress are approved.

## Verify the controlled HTTPS origin

Record a pass or a failure for each applicable check. Include the build, environment, time, reviewer and an internal evidence link.

- Verify certificate and hostname on the approved operator origin. Confirm the browser uses the intended WebAuthn relying party and the application uses the approved proxy configuration.
- Enroll a dedicated test operator through the restricted operator process. Verify the sign-in requires WebAuthn user verification after the password and rejects expired enrollment. Verify a tenant account and an unverified or revoked operator cannot open a platform page or submit a privileged action.
- Verify that revoking an operator removes access on the next protected request. Open a new session and verify the same revoked account remains denied. Confirm a second authorized operator can still sign in.
- Verify that ordinary origins, public tenant clients and direct application ingress cannot access the emergency route. Confirm only the restricted emergency path accepts the separate approved emergency identity. Verify routine Platform Admin and tenant accounts cannot use Django emergency privileges.
- Rehearse emergency recovery on a disposable environment. Confirm that the old emergency session and old credential lose access after recovery and that the replacement signs in. Rehearse a lost routine security key using the approved replacement process, including revocation of the lost grant and issuance to a separately verified account. Confirm the operator can recover without changing a tenant Manager's privileges.
- Exercise an authorized and a denied routine status transition with the [Phase 2 access contract](../requirements/PHASE_2_ACCESS_AND_MIGRATION_CONTRACT.md) as the reference. Confirm the approved routine action has a transactional audit event and the emergency site cannot serve as a routine write path.

## Cutover and rollback

Proceed only after the HTTPS and emergency drills pass and the owner explicitly approves the named change and rollback plan. Record the authorized time window, operator, reviewer and intended state changes. Keep tenant traffic and signup at their approved settings. Separate approval is required for any legacy Manager privilege change. Preserve Manager identities, memberships, inventory assignments and historical audit attribution.

If normal operator sign-in, revocation, restricted ingress or recovery fails during the approved window, stop further privilege changes. Close the new operator ingress using the approved rollback plan and preserve the restricted emergency route for the custodian. Keep the affected grants and evidence for incident review. Revoke any compromised or test-only grant, verify the remaining authorized access, and record the restored state.

Use an approved image rollback only with a proven compatible schema. If the rollback requires a restore, stop and obtain approval for the database and media recovery plan. Confirm the recovery point and account for writes since that backup before executing any restore. Verify tenant access, retained history and both operator access paths before closing the change record.

Do not include passwords, authenticator material, enrollment codes, cookies or backup secrets in drill logs, screenshots or Jira. Record operator references and evidence locations in the restricted change record.
