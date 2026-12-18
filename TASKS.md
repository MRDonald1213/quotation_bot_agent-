# Freight AI delivery checklist

## Verified in the local pilot

- [x] Audit existing authentication, Gmail, storage, model selection and quotation workflows. Capture a 156-test baseline.
- [x] Isolate company accounts, master CSV, SQLite database, documents, jobs, supplier search and exports. Protect owner and member actions on the server.
- [x] Provide three-step company setup, new and existing account invitation acceptance, expiry, replacement and revocation, and member removal. Verify two company workspaces across a full server restart.
- [x] Preview and apply supplier and rule uploads in CSV or Excel. Retain import history.
- [x] Apply versioned, mode-specific rules and allowed values to destination extraction. Require reanalysis before approving under changed requirements.
- [x] Create freight requests. Auto-link a matching request reference or corroborated supplier thread when route and cargo agree. Let an owner review unmatched offers or move undecided offers between compatible requests.
- [x] Preserve verified totals and human acceptance. Export dated PDF and Excel reports, and retain the comparison CSV.
- [x] Provide an isolated, resettable guided demo with clarification, simulated reply, decision, PDF, Excel and customer price preview.

## Partial or still open

- [ ] Verify company Gmail OAuth and sync against a dedicated, authorized Google test inbox. The encrypted read-only connection, scoped background sync, initial date, revocation and inbound reply processing are implemented and tested with simulated Google endpoints. A live profile-only check confirmed the current mailbox belongs to the legacy workspace.
- [ ] Verified corporate email, Google sign-in and password recovery. Invitation links are created and shared manually. Live sending remains disabled in the company pilot.
- [ ] Extend branding beyond the company name. Add provider management and complex rule expressions. Versioned simple rules, strictness and permitted warning exceptions work.
- [ ] Add a column mapping UI for arbitrary supplier spreadsheets. Current imports use template headers.
- [ ] Expand request association beyond reference, thread, route, cargo and optional mode. Add bulk merge and split. Current individual moves are audited.
- [ ] Validate scoring against an independently assessed pilot cohort. Obtain real response timestamps before using speed.
- [ ] Finish dynamic translations for inherited screens, correspondence and report languages. Review all roles, keyboards, devices, buttons and failure states.
- [ ] Measure active work and error rates over a paired pilot. Validate production controls and Google verification before deployment.

## 2026-12-13 · Foundation verification

VERIFIED — 169 tests and scripts/verify_company_restart.py. Two Uvicorn processes, two owners and three employees in six memberships, fresh Chromium logins, source isolation, single-use invites and revocation. SIMULATED ONLY — extraction in restart test and company OAuth. Live consent outstanding. Company storage configured locally, no legacy mail migration.

## 2026-12-13 · Review and policy

VERIFIED — 170 tests. Company Approvals API, provisional rates, strict source checks bound to proposal values, review and import separation. SIMULATED ONLY — Gmail reply, retry, grouping and clarification. Live mailbox deliberately disconnected. Existing explicit RFQ/thread and compatible cargo gates retained.

## 2026-12-13 · Commercial review

VERIFIED — 178 tests incl policy change, commercial permission denial, customer PDF exclusion and XLSX formula/filter checks. SIMULATED ONLY — RFQ generation, local approval, simulated delivery. Ranking suppresses results below 80% observed metric coverage. No mailbox modification or real dispatch.

## 2026-12-14 · Demonstration and final assessment

- VERIFIED — 187 tests passed, including 31 company pilot cases. Fresh processes, 24 concurrent requests and two-company browser access checks passed. Review states, conditional completeness, scoped scoring, report branding, privacy tests, commercial draft revisions, approvals and export checks passed.
- SIMULATED ONLY — guided buying workflow and archive with 20 suppliers, 30 requests, 120 quotations, 45 clarification drafts and 35 replies. The simulated inbox and company delivery do not establish live delivery.
- VERIFIED — the configured endpoint returned an RFQ extraction and a briefing for fictional data on retest. A prior RFQ attempt returned unavailable. Reliability remains unproven.
- IMPLEMENTED BUT NOT VERIFIED — exhaustive interface coverage and translation consistency. Chromium evidence covers 65 screenshots and three languages for the walkthrough.
- BLOCKED — live company Gmail authorization and real commercial delivery require the user's participation and authorization.
- NOT IMPLEMENTED — remaining inherited screen translations, independent language settings for reports and correspondence, corporate email verification, account recovery and a measured human baseline.

See the [feature audit and test instructions](docs/IMPLEMENTATION_AUDIT.md).
