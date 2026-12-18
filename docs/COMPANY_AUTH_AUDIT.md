# Company accounts and storage audit

## Where the data lives

Paths are relative to the `freight-agent` directory unless the deployment config sets an absolute path.

| Data | Storage |
| --- | --- |
| Legacy freight workflow | `data/freight.db` for quotation records, proposals, evidence, drafts, and Gmail metadata. `data/workspace` stores source files. `mock_data/Supplier_Master_Database.csv` is the configured legacy supplier master and can hold actual imported records despite the directory name. |
| Company profile and setup | `data/companies/registry.sqlite3`, or the registry under `COMPANY_PILOT_DIR`. |
| Employees and passwords | The registry's `user_accounts` table stores email, name and a salted scrypt password hash. Company credentials are separate from the legacy login and Gmail. |
| Memberships, permissions, invitations and sessions | The same registry. Roles and grants belong to the membership. Stored invitation and session tokens are hashed. Sessions are company-scoped and expire after eight hours. Pending invitations expire after 72 hours. |
| Company quotations and supplier records | Each company has its own `workspace.db`, `Supplier_Master_Database.csv`, and `files/` directory under `COMPANY_PILOT_DIR`. The tenant's initial CSV copies only the shared header. |
| Gmail credentials | The existing legacy OAuth file is `data/google-oauth-token.json`. Company OAuth uses a separate encrypted `gmail.json` under the selected company directory. |

The local ignored `.env` enables the company pilot with persistent storage in `data/companies`. The template keeps the pilot opt-in. The legacy workspace is configured, and the standalone pilot launcher can use a different registry directory. Set a stable `COMPANY_PILOT_DIR` for company accounts you intend to keep. Switching directories opens a different registry. Legacy administrator web sessions, in-flight jobs, and pending OAuth handshakes are in memory.

## Verified

- A read-only database inspection linked the specified Gmail account to the legacy store. Google's profile endpoint confirmed the account. The check refreshed the token in memory and kept the file byte-for-byte unchanged. No mailbox messages were requested, sent, or passed to a model.
- Two separate server processes used the same on-disk synthetic pilot directory. Playwright created two companies, accepted three employee accounts with four memberships, imported separate supplier and quotation records, stopped the server, and signed in again from clean browser contexts. Verified access to each company's own documents and denial of cross-company source access.
- One employee joined both companies with one password and selected a workspace at sign-in. Grants stayed with the membership. An accepted link failed on reuse. Removing the other employee blocked both their active session and subsequent workspace sign-in.
- Regression tests cover invitation expiry, company-scoped permission changes, legacy authentication with the development shortcut disabled, and an old-format registry migration that preserves accounts, roles and active sessions.
- Gmail connection, refresh, synchronization, and tenant isolation also run against simulated Google endpoints. The live company OAuth flow needs the mailbox owner's consent. If the legacy inbox is used for a designated test company, use a new read-only grant and a controlled cutoff. Keep background sync disabled until the intended handling of incoming email is approved.

## Backup and migration

Before deploying the changes to existing company accounts, stop the instance and keep a protected copy of its registry, company databases, master CSVs, and source directories. Keep any Gmail encryption key with the deployment's secret backup. The registry upgrade creates a private SQLite backup before copying existing account and session records into new tables. It keeps the old tables and leaves freight and Gmail files in place. The isolated migration test verified the backup and readback. To roll back, stop the app, keep a separate copy of the post-upgrade registry, then restore the pre-upgrade backup and run the previous code. Records added after the upgrade will require separate reconciliation.

## Remaining actions

1. For the normal legacy instance, set a private `ADMIN_USERNAME` and `ADMIN_PASSWORD` before restarting on the updated code. The built-in development login is disabled by default. Existing running processes keep their original code and settings until restarted.
2. Keep the pilot directory and company token key stable. On this machine, these are configured. Use the existing Gmail only after the owner explicitly connects it to the intended workspace. A separate test inbox avoids pulling live freight correspondence into the pilot.
3. Before public rollout, implement independent corporate email verification and recovery, add deployment-level protections, and exercise the operational backup and restore procedure. The pilot verifies possession of the manually shared invitation link and, for an existing user, the current password.
