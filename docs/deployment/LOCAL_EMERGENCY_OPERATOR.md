# Local emergency operator recovery

TORY-74 provides a standalone Django emergency superuser for local `/ops-admin/` recovery. Use it only with an authorized disposable or local development database. The command requires `DJANGO_ENV=development` or `test` and a loopback PostgreSQL host. It creates no business, membership, or inventory assignment. Production operator MFA and the separate Platform Admin role are tracked separately.

## Provision and verify

1. Load the local environment and confirm the database points to the intended local instance.
2. In an interactive terminal, run:

   ```powershell
   python manage.py emergency_operator provision --email emergency@example.test
   python manage.py runserver 127.0.0.1:8000
   ```

3. Choose a unique password under the configured password policy when prompted. Store it in the authorized operator's password vault. Use a private browser session to sign in at `http://127.0.0.1:8000/ops-admin/` and verify the admin index loads without changing tenant data.
4. Confirm that the new account has no business membership, including inactive memberships. Keep the existing Manager's account, assignments and history in place.

## Rehearse recovery

1. While the new operator has a browser session open, run this in a local terminal with the same database configuration:

   ```powershell
   python manage.py emergency_operator recover --email emergency@example.test
   ```

2. Enter a different password. Reload the existing browser session and confirm it returns to the sign-in page. Confirm the old password fails and the replacement signs in. Update the vault only after verification.
3. Record the test environment, operator identity, outcome, and reviewer in a restricted handover. Keep the legacy Manager's privileges until a replacement and the recovery procedure have been verified and the owner separately approves the transition. Never delete the Manager, membership, or historical records.

Recovery rejects tenant members, inactive accounts and non-superusers. If the dedicated account is unavailable, keep existing operator access and provision a new standalone account under an unused address. Do not reactivate or elevate an existing tenant identity through this procedure.
