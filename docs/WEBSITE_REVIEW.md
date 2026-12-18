# Freight AI website review

Reviewed the full local application and the pilot checkout at `44b1b96`. The focused password recovery review covers `0e18eda..44b1b96`. The changes are local. No production data, email delivery, deployment settings or external accounts were used. This was a defensive code and performance review, with no live penetration test or blanket security assurance.

## Priorities before expanding the pilot

1. **Protect recoverability.** The pilot documentation describes a single writer and encrypted Neon checkpoints every 15 seconds plus checkpoints for writes. A process failure can lose recent background work. A checkpoint can propagate a deletion. Establish an independent backup schedule, document retention and test restoring to an isolated instance. Keep one writer until the storage design changes. See `cloud/store.py` and `cloud/run.py`.
2. **Verify account ownership before wider registration.** The pilot invitation gates registration, but the current registration flow creates the account without verifying the mailbox. Keep the invitation gate. Before public registration, add a separate verification flow with expiry and an explicit ownership check. This changes onboarding and was left outside the cleanup. See `api/company.py` and `services/company_accounts.py`.
3. **Confirm operational limits before rollout.** Authentication throttling uses a process-local peer counter. Check how the hosting proxy identifies callers and how multiple legitimate users share that limit. Keep forwarded headers untrusted until the proxy boundary is established. Test a real reset on an authorized test mailbox after the Apps Script deployment. Script readiness alone cannot establish inbox delivery.

## Implemented and measured

| Area | Baseline | Updated local release |
| --- | --- | --- |
| Label queries on 100 synthetic intake records without quotations | 200 SQL statements | 1 statement |
| First transfer of 25 dashboard JS and CSS assets | 717,564 bytes | 195,310 bytes with gzip |
| Unchanged assets on a repeat load | 25 complete bodies | 25 HTTP 304 responses with ETags |
| Ordinary inbox with 1 and 100 messages | Per-message lookups | At most 6 SQL statements in both fixtures |
| Idle attachment checkpoint | Re-read and hash every file | Reuse the committed digest for unchanged regular files |

These figures measure SQL statement counts and HTTP response body bytes. They exclude network latency, headers and Render cold starts. The inbox fixture has one intake per email and no unresolved reply associations. Ambiguous replies still require target lookups. The asset benchmark read unique CSS and JavaScript references in the release `index.html` and counted raw TestClient streams with gzip enabled. Conditional requests still reach the server. [MDN describes HTTP revalidation](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control).

- The CLI, review pages, inbox, supplier actions and draft summaries share batched display naming. Labels select the earliest record by creation time and ID for a tie. The old single-record lookup had no explicit order. The inbox now uses the same intake for its label, document link and diagnostic. No stored quotations or ranking rules were changed.
- Inbox and notification timers pause while hidden, resume on visibility and stop when leaving the page. A slow automatic refresh cannot start another scheduled refresh in parallel. Gmail background synchronization stays server-side. The unused second job polling implementation was removed.
- API responses keep `no-store`. Cloud error responses now get the same privacy headers as successful requests. Document details omit physical storage locations. Invalid JSON produces a generic error. Byte ranges bypass compression.
- Checkpoint optimization records file metadata only after the save succeeds or unchanged content is confirmed. SQLite is always backed up, including committed WAL changes. The tests use temporary SQLite and a simulated remote connection. A live Neon restore was outside this review.
- Ruff found and the cleanup removed 13 unused imports and 5 unused bindings. Existing provider integrations and unrelated user files remain intact.

## Code worth keeping

The account registry uses salted scrypt password hashes, digested session identifiers and explicit write transactions. Recovery validates the latest acknowledged code, limits attempts and revokes existing sessions after success. The Gmail integration derives per-workspace encryption keys for stored tokens. The mailer verifies signed receipts. The separate authorization and delivery tests make each of these changes easier to review. [OWASP recovery guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) provides a useful baseline for future changes.

## Standards

1. **Medium, fixed.** Recovery tests inherited process credentials despite dotenv being disabled. An isolated fixture now clears provider and demo variables. The tests also passed with simulated conflicting environment values.
2. **Medium, documentation corrected.** Dedicated Gmail OAuth provisioning needs an independent registered administrative redirect. The workspace callback is reserved for pending mailbox grants. See the password recovery section in the README.
3. **Low, fixed.** The documentation now describes duplicate protection for sends and the shared Apps Script limit. Readiness probes do not consume reservations.
4. **Low, improved.** Expected provider rejections and validation failures now use domain error classes. The connected mailbox validation error retains its existing ValueError contract. Generic failure responses and sanitized logging remain in place.
5. **Maintainability, improved.** The request handler passes the selected delivery mode explicitly. Brevo has its own sender function and logging uses the original mode. The standalone script check retains its own configuration guard.

## Spec

1. **Delivery confirmation remains a separate operational check.** This review used simulated providers. A signed provider receipt cannot verify delivery to the inbox.
2. **Readiness mismatch fixed locally.** The script checks its shared 20 send reservations per 180 seconds and its daily quota. Tests cover exhaustion and recovery after the window. Updating the hosted script requires publishing a new Apps Script version.
3. **Migration constraint documented.** The prior manual Google recovery option was removed in the earlier sender migration. A disconnected owner needs a dedicated service sender. The dedicated Gmail and Brevo alternatives remain supported. Owner-requested recovery is separate from supplier email approval.

## Repeatable verification

Run these commands from the application folder and repeat them in the release checkout with the corresponding dependencies installed.

```sh
python3 -m pytest -q
node tests/polling.cjs
node cloud/reset-mailer/test.cjs
uvx ruff check src/freight_agent cloud --select F
```

Browser verification used headless Chromium with a temporary registered workspace and external network requests disabled. It exercised inbox visibility, notification polling, navigation, quotations, comparison, suppliers, drafts and overview. No browser errors or failed HTTP responses were observed on those paths.

**Review totals** · Standards 5, highest severity tied between test isolation and sender setup documentation. Spec 3, highest implementation issue was mailer readiness reporting capacity while the shared limit was full.
