# Freight AI implementation plan

1. Capture the baseline and inventory the prototype against the master request.
2. Extend the existing daisyUI shell and preserve the dark public login.
3. Add a local company registry and isolate existing freight applications by workspace before enabling invitations or imports.
4. Validate and version supplier and requirement imports. Connect approved versions to extraction and eligibility.
5. Add company mailbox activation, encrypted credential storage, request grouping, revision review and approval checks.
6. Add audited reports and the isolated walkthrough. Add customer pricing and supplier intelligence after the underlying decisions are reproducible.
7. Complete RFQ drafting, localization, production security verification and visual acceptance.

Keep the existing local database separate. A company pilot starts in a new workspace. Existing operational data stays in its original workspace until an explicit migration is designed and tested.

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
