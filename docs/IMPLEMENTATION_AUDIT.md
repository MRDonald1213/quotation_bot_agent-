# Freight AI Agent · Company pilot audit

14 December 2026 · Local testing on macOS, Python 3.14, Uvicorn and Chromium

[Open the screenshot gallery](../artifacts/company-audit/index.html) · [Company storage audit](COMPANY_AUTH_AUDIT.md) · [Run instructions](../README.md) · [Checklist](../TASKS.md)

The local pilot can be evaluated now. Public release is still pending. Evidence below distinguishes observed behavior from predictions about a live operation. VERIFIED applies to the narrow behavior described in that row. Real provider checks used fictional data exclusively. Real mail and commercial operations were excluded.

## 1. Implementation and 2. Independent verification

| Feature | Status | Evidence and limits |
| --- | --- | --- |
| Local database architecture and persistence | VERIFIED | Separate registry and company stores. Two server processes opened the same accounts and offers. See section 5. |
| Individual employee registration and authentication | VERIFIED | Five individual credentials, two owners, three employees, a two-company employee and workspace selection. |
| Company registration, invitation, membership and removal | VERIFIED | Browser joins plus API checks for expiry, replacement, mismatched address, revocation and reuse. |
| Owner, member and delegated permissions | VERIFIED | Cross-company source and proposal reads denied. Team administration, imports, email approval, warning exceptions, margin visibility and acceptance are controlled on the server. See limits on exhaustive combinations below. |
| Passwords, sessions and built-in development login | VERIFIED | Salted scrypt hashes and digests of opaque session and invitation tokens. Company mode rejects the legacy shortcut. No live user password placed in source. |
| Concurrent Google SDK initialization | VERIFIED | Gmail imports moved into application startup. The restart script issued 24 concurrent first-load inbox and draft requests. All returned HTTP 200 with the test mailbox disabled. |
| Company OAuth token storage | SIMULATED ONLY | Per-company Fernet encryption with keys derived from a private server key. Fake Google authorization, refresh and isolation tests. Existing legacy grant left separate. |
| Supplier directory and company requirements | VERIFIED | Preview and apply template CSV/XLSX, version changes, mode-specific rules, allowed values, required fields, clarification eligibility and stale proposal blocking. |
| Strictness levels | VERIFIED | Flexible shows incomplete rates separately without ranking. Standard enforces approval and import gates. Strict additionally requires a recorded source check for unverified suppliers or flagged results. Changes invalidate the check. An owner can check a previously approved record before import. |
| Warning exceptions | VERIFIED | Explicit grant and a permitted rule are required. High-confidence grounded allowed-list exceptions require a reason. Missing values stay missing. |
| Hosted quotation extraction and RFQ processing | VERIFIED | One successful configured endpoint run on fictional RFQ text, five fields, three separate draft recipients, three document results and an AI briefing. Supported inputs can also use local parsing rules. The result does not establish which process supplied each field. |
| Automatic request grouping | VERIFIED | A single explicit RFQ reference or corroborated supplier thread is checked against route and cargo, plus mode where supplied. Incompatible modes are excluded. Ambiguous or unmatched offers stay visible for confirmation. |
| Supplier clarification and replies | SIMULATED ONLY | Missing information drives follow-up drafts, simulated replies, source history and re-evaluation. Ambiguous replies require human review. No live delivery claim. |
| Approval dashboard | VERIFIED | Quotations, clarification drafts and commercial reviews. Tested opening a specific RFQ, approving a quotation and importing it separately. |
| Duplicate prevention and failure recovery | VERIFIED | Duplicate documents, repeat imports, repeat offers, invalid input, stale revisions, invitation replay and changed rules have regression coverage. No claim of atomic recovery across multiple databases. |
| Comparison and human decision | VERIFIED | Date and request scope, compatible units, confirmed costs, expiry, unknown fees, ties and revision checks. A human confirms the decision. No automatic acceptance. |
| AI recommendation and explanations | VERIFIED | Server calculates the supported findings. A model orders validated observations with a deterministic fallback. A successful daily briefing used the configured provider. Unverified manual uploads do not become preferred suppliers. |
| Supplier history, ranking, country and route filters | VERIFIED | Repeated offers, minimum observations, price eligibility and owner-configurable weights. Detail view links to source proposals. See calculation rules below. |
| AI ordering of supplier score explanations | SIMULATED ONLY | Controlled model returned a complete ordering of the actual calculated factors. Browser history expansion and API explanation were checked separately. |
| RFQ drafting | VERIFIED | A hosted model parsed a fictional request and selected questions. Only approved or preferred matching contacts receive separate local drafts. No other supplier list is used in the generated message. |
| Customer pricing and local commercial review | VERIFIED | Decimal markup, margin, fixed profit, fees, source validity, revision checks and approval. An edit resets approval. Commercial delivery is simulated. |
| Customer PDF and separation from internal figures | VERIFIED | Parsed PDF text checked for supplier identifiers, internal cost, margin and profit. Restricted preview fields. Added negative tests for formatted costs and multilingual terms. Arbitrary human text still needs review. |
| Branded procurement PDF, Excel and CSV | VERIFIED | Company name, Azerbaijani and Cyrillic text, workbook formulas, filters, typed prices, date scope and PDF export tested. The Excel file has Summary, Price Breakdown, AI Recommendation and Quotations sheets. Excel shows calculated findings. The CSV carries the daily briefing. |
| Company entry and authenticated visual design | VERIFIED | Separate sign-in and registration, guided onboarding, violet daisyUI controls, corrected active navigation, form alignment, responsive approval cards and mobile demo steps. |
| Localized entry and walkthrough | VERIFIED | English, Azerbaijani and Russian mobile controls, archive, transitions, both report downloads and reset. Original fictional messages keep source language. |
| Live company mailbox operation | BLOCKED | Company owner consent and a designated test mailbox with allowed contents required. |
| Live commercial delivery | BLOCKED | Outside current authorization. Company pilot has no live commercial dispatch implementation. |
| All controls, languages, roles, device combinations and edge states | IMPLEMENTED BUT NOT VERIFIED | Navigation and selected journeys checked. No exhaustive interaction or browser matrix. |
| Complete translation of inherited screens and independent output languages | NOT IMPLEMENTED | Some dynamic values, validations and correspondence remain English. |
| Complete replacement of legacy styling with daisyUI | NOT IMPLEMENTED | Existing layout, charts and older UI retain their styles. New components use the installed daisyUI build. |

### Calculation rules

The historical window covers today and the preceding 364 days in the workspace time zone. The service uses the latest visible proposal for each source. Country matches either endpoint and route selects the city pair. A score uses imported offers from approved or preferred suppliers. Unverified offers can be inspected. They cannot improve a score.

| Measure | Default weight | Calculation per observation |
| --- | ---: | --- |
| Completeness | 25% | 100 × initially present mandatory fields / applicable mandatory fields, including company rules. A later reply does not rewrite initial performance. |
| Relative price | 25% | 100 × lowest confirmed eligible cost / this confirmed cost. At least two positive verified prices in a comparable group on the same receipt day. |
| Reply speed | 20% | 100 minus elapsed whole 1,728-second intervals, floored at zero. Requires a recorded sent time followed by a reply. |
| Consistency | 15% | 100 for intake with no recorded issues or uncertainty, otherwise zero. |
| Clarification efficiency | 15% | 100 / (1 + recorded supplier reply rounds). |

Each factor requires at least three observed samples. The final score is the sum of eligible factor means times their weights, divided by covered weight. Less than 80 out of 100 weight points yields insufficient data. Missing speed is unknown. The 80% threshold is a pilot design choice so a read-only mailbox can still support a partial score. These scores concern quotation quality. They cannot establish delivery reliability.

Pricing starts with confirmed cost plus additional commercial fees. Markup multiplies cost by 1 + percentage. Gross margin divides cost by 1 − percentage and must be below 100%. Fixed profit adds a currency amount. Decimal results round half up to cents. Customer pricing uses the quote currency. No new FX assumptions were introduced.

## 3. Simulated journeys

- SIMULATED ONLY — Google authorization, background mail, refresh, duplicate intake, reply association and follow-up. Two suppliers over three rounds yielded scores of 100 and 93.75. A controlled model explained the observed price difference.
- SIMULATED ONLY — local approval and delivery state change for RFQs and customer offers. No Gmail writes or orders.
- SIMULATED ONLY — public-style local demo without registration. The archive contains 20 fictional suppliers, 30 requests, 120 quotes, 45 clarification questions and 35 replies. Twenty requests have a recommendation and ten remain unresolved. Cases include different currencies, revisions, expiry, duplicate and unknown suppliers. Archive entries are read-only examples. The main guided case is interactive.

### Five-minute walkthrough

1. **0–1 minute** · Open [Explore demo](http://127.0.0.1:8765/demo). Compare A at USD 2,500, B at USD 2,200 plus unknown handling, and C at USD 2,450. Open the source quotations.
2. **1–2 minutes** · Inspect historical supplier profiles. Review B's clarification. Approve it and choose simulated sending.
3. **2–3 minutes** · Apply the sample reply. Handling adds USD 650. B now costs USD 2,850. C is USD 400 cheaper.
4. **3–4 minutes** · Choose the supplier yourself and confirm the simulated decision. Download both internal reports.
5. **4–5 minutes** · Preview customer pricing. For C, a 20% gross margin and zero additional fees gives USD 3,062.50. Inspect the archive, then reset.

## 4. External verification

The first hosted RFQ test returned unavailable. The second extracted all five facts. Both runs produced confirmed totals of USD 2,400 and USD 2,450 and left the USD 2,150 quote without a confirmed total because charges were missing. The model generated a briefing. No production reliability or extraction-accuracy percentage can be inferred from two attempts. [Attempt one](../artifacts/company-audit/checks/freight-model-results.log) and [attempt two](../artifacts/company-audit/checks/freight-model-retest.log).

Company Gmail remains disconnected. The existing mailbox belongs to the legacy installation. Company sync and legacy polling are off. Real supplier response times, live Gmail end-to-end operation, representative multilingual files and actual manual time saved remain unmeasured.

## 5. Architecture and persistence evidence

The local private configuration points at a persistent directory under `data/companies`. A 0600 registry stores accounts, memberships, invitations, sessions, company profiles, imports, audit entries, weights and commercial drafts. Each company has its own private directory, SQLite workspace, supplier CSV, documents and separate encrypted Gmail file if connected. The original legacy data remains in place. See [architecture](../ARCHITECTURE.md).

The latest synthetic run used `data/restart-1797177882/companies`, outside the operating registry. Uvicorn process 98685 stopped and process 98696 opened the same files. Five accounts held six memberships before the revocation test. Fresh browser contexts reauthenticated across the two companies. The shared employee had different rights in each. Foreign source and proposal IDs returned 404. Revocation forced 401. Registry and both workspace integrity checks returned ok. [Process log](../artifacts/company-audit/checks/restart-repeat.log).

## 6. Regression evidence

The project baseline was 156 tests. Milestone results were 169, 170, 178 and 184 passing. Further regression work brought the final count to [187 passed](../artifacts/company-audit/checks/freight-regression-final.log), including [31 company tests](../artifacts/company-audit/checks/company-final.log). They are included in the total. The browser runs are separate.

Reproduce from the application directory with development dependencies, Playwright and its Chromium browser installed. Use a free local port 8773 for these sequential scripts.

```bash
python3 -m pytest -q tests/integration/test_company_pilot.py
python3 -m pytest -q
python3 scripts/verify_company_restart.py "data/restart-$(date +%s)"
python3 scripts/verify_company_ui.py
python3 scripts/verify_demo_locales.py
python3 scripts/company_audit_gallery.py
```

The optional `RUN_SYNTHETIC_MODEL=yes python3 scripts/verify_synthetic_model.py` makes hosted requests with fictional input and may consume existing quota. The other checks use test doubles or an isolated walkthrough. The isolated settings screenshot shows the test provider, while the local pilot selects the configured OpenAI-compatible endpoint.

### Standards review

Six findings concerned the strict approval dead end, unavailable response timing, persistence boundaries, timestamp storage, unverified price samples and oversized route orchestration. Changes added review after policy change, explicit weight coverage, registry adapters, UTC text for new audit/import records and price exclusions. The company route module remains large. Legacy expiry fields retain their existing representation.

### Specification review

Six findings concerned score availability, strict review, member RFQ controls, allowed exceptions, historical prices and template-only RFQs. Regression checks cover these changes. The model chooses approved RFQ questions to constrain unsupported claims. Human review remains mandatory.

## 7. Visual evidence

[65 Playwright captures](../artifacts/company-audit/index.html) cover login, registration, onboarding, company setup, dashboard, approvals, requests, quotations, mailbox, drafts, suppliers, performance, comparison, archive, settings, notifications, offers, assistant and demo. [62 viewport measurements](../artifacts/company-audit/checks/viewport-overflow-px.txt) recorded zero document-level overflow. The final route run logged no HTTP failures or uncaught page errors. [Three additional mobile runs](../artifacts/company-audit/checks/demo-locales.log) checked translated steps and actual downloads. No screenshot uses real company records.

[Desktop approvals](../artifacts/company-audit/1440-desk.png) · [Tablet comparison](../artifacts/company-audit/820-comparison.png) · [Mobile walkthrough](../artifacts/company-audit/ru-archive-mobile.png) · [Customer draft](../artifacts/company-audit/customer.png)

## 8. Remaining limitations

- The inherited workspace still contains English dynamic messages and custom layout styles. Two daisyUI join-selector optimizer warnings remain. Safari, Firefox, every permission combination and every action were not exhaustively exercised.
- Corporate email ownership checks, independent password recovery, SSO, custom logo layouts, general spreadsheet mapping and bulk request merge/split are absent. A single-process local pilot has no production failover.
- Customer documents exclude structured costs. Free text filters can miss paraphrases or reject a matching number for another reason. Review terms and attachments before sharing. Internal reports contain procurement data and must remain internal.
- Approving and importing a complete quotation are separate actions under the repository rules. Company-specific extra fees must be mandatory in the requirements sheet if they should block import itself. Missing costs always disqualify a confirmed price. Manual uploads lack sender verification.
- The simulated archive is independent of real purchasing records. Draft approval does not establish email delivery. Historical scoring lacks actual delivery KPIs. A crash between RFQ request creation and draft storage may require reconciliation.
- Previously staged supplier CSVs and backups under `mock_data` may contain genuine source records. They were left intact. Do not publish the current staged set. Keep the ignored environment, tokens, databases and any sensitive history private. The previously shared API key was not changed.

## 9. What the owner needs to do

1. For a demonstration, open [the local walkthrough](http://127.0.0.1:8765/demo). No credentials or Google consent required. Restart from the application folder with `freight review --port 8765 --no-open` if needed.
2. To use the persistent pilot, [register the intended owner](http://127.0.0.1:8765/company) using a private password. Choose the business type, time zone, approved suppliers and mandatory fee rules. Share invitations privately. Do not enter confidential material while testing the hosted model.
3. Only for a live check, choose a dedicated, permitted test mailbox containing sanitized examples. As owner, open **Settings → Open connections → Connect Gmail** and grant read-only consent. Choose an appropriate cutoff. Authorize the scope of further testing separately before using operational mail.
4. Confirm the minimum coverage and ranking weights with procurement staff. Time the same anonymized cases manually and with the app. Record field errors, mislinked replies, total errors and active minutes. A person must still approve, import and select offers.
5. Before wider use, replace any real key previously shared in chat through private configuration, arrange protected backups including the company encryption key and review publication contents. No additional credential needs to be posted in chat.

No public deployment, purchases, outgoing mail, automatic commercial decisions or ERP/TMS writes were performed.
