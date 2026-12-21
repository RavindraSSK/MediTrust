# Clinical access and recovery

Use synthetic data only. This change is for a demonstration system. It does not establish regulatory compliance.

## Upgrade

1. Back up the database. Verify the configured ADMIN_EMAIL belongs to the intended administrator and that the account is approved. An existing non-admin account will never be promoted on restart. Use an unused address when creating a new administrator. Configure ADMIN_PASSWORD before the first startup. It seeds the initial password once. Changing the environment variable does not overwrite a changed password.
2. Set APP_ENV=production, provide a private JWT_SECRET shared by the workers, and configure the intended frontend origin. Use HTTPS. Start one API process first to create the access_sessions, password_recovery and audit_events tables. Deploy the frontend and API together. Old tokens have no session record, so everyone must sign in again.
3. Review existing doctor–nurse assignments before enabling the new application. Each approved clinician sees their own records and the records authored by directly assigned, approved teammates. Assignment grants include historical records. Removing the assignment ends that shared access on the next request. Administrators can still see all cases, including older records without authors. No organization or hospital boundary is enforced.
4. Review pending approvals. Public signup is limited to nurses and doctors. Changes to roles or approval remove existing sessions and assignments. Recreate authorized assignments explicitly. Accounts with clinical history can have access revoked instead of being deleted.
5. Exercise the handoff in staging and check SMTP delivery to a controlled test mailbox. Use SMTP_HOST, SMTP_PORT, SMTP_FROM_EMAIL and provider credentials where needed. Use STARTTLS or SMTP_USE_SSL with the appropriate port. Delivery is disabled without encryption or sender configuration.

## Behavior and limits

The browser keeps the bearer and profile in tab session storage. Logout immediately clears local storage for that session and requests server revocation. If the network is offline the request can fail, leaving the server session valid until expiry or revocation. Password changes and resets invalidate all sessions. A successful code check returns a grant kept in memory. Codes expire after ten minutes or five failed attempts. A verified grant expires after five minutes and can be used once. Requests get a generic reply even if sending fails.

Login and IP-based recovery limits are per worker. Use shared edge throttling and trusted proxy forwarding for multi-worker deployment. Database-backed code attempts and resend cooldowns are shared. Audit events record account and record identifiers for mutations, not names or clinical details. HTTP logs use route templates. Restrict access and define retention for both. Existing logs are unchanged. The web client uses POST for patient searches. Older authenticated GET clients can still place names in proxy logs, so migrate them and disable query-string logging.

## Verification

Run the backend suite with pytest and the Guided demo workflow. The live job uses a fresh SQLite database. The test suite replaces email delivery with a controlled callback. Verify PostgreSQL upgrades, backups and external SMTP separately before release.
