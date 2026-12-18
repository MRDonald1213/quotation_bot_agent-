# Freight AI Agent workspace design verification

The current browser app was checked at 1440 × 900 and 390 × 844. Overview, Quotations and Comparison were also checked at 1280 × 720 and 768 × 1024. The visual references were the workspace clip at 0.0, 4.4 and 10.9 seconds and the existing login theme.

| Actual path | Role | Pattern | Desktop | Mobile | States exercised | Remaining issues or untested states |
|---|---|---|---|---|---|---|
| / | Public | Public overview | Checked | Checked | Navigation to welcome | Public copy uses the existing example |
| /welcome and /welcome#how-it-works | Public | Help and onboarding | Checked | Checked | Sign-in link | No external help service exists |
| /login | Public | Authentication | Checked | Checked | Invalid credentials, pending, retry, successful deep-link redirect | Existing layout is preserved |
| /app#/ | Admin and reviewer | Dashboard | Checked | Checked | Received counts, dated activity, workload fallback | Activity uses a chronological list |
| /app#/quotations | Admin and reviewer | Collection | Checked | Checked | Search, open record, back navigation, restored query | Archive mutations were not run in the browser |
| /app#/archived and /app#/archived/{id} | Admin and reviewer | Collection | Collection checked | Collection checked | Existing archived list and links | Legacy direct path with an ID resolves to the archived list |
| /app#/proposals/{id} | Admin and reviewer | Split review | Checked | Checked | Source excerpt selection, active field | Approve and import mutations covered by the automated suite |
| /app#/quotations/{id} | Admin and reviewer | Canonical review | No fixture | No fixture | Shared controls and shell | Live browser data exposed proposals instead of canonical quotation detail |
| /app#/comparison | Admin and reviewer | Matrix and cost chart | Checked | Checked | Compatible group, unknown totals, detail dialog | No carrier decision was recorded |
| /app#/comparison?shipment=… | Admin and reviewer | Legacy comparison detail | Shared route checked | Shared route checked | Existing URL retained | Shipment-specific browser query not exercised |
| /app#/inbox, /app#/documents, /app#/gmail | Admin and reviewer | Mailbox | Checked | Checked | Existing queue, list and preview | Live sync and reply linking not run |
| /app#/documents/{id} | Admin and reviewer | Source reader | Checked | Checked | Parsed document, responsive wrapping | PDFs vary by source |
| /app#/gmail/{id} | Admin and reviewer | Activity redirect | Not exercised | Not exercised | Existing redirect to Notifications | No separate message detail view exists at this URL |
| /app#/drafts | Admin and reviewer | Collection | Checked | Checked | Draft listing | Unsaved, sending and delivery failures not exercised |
| /app#/email-draft/{id} | Admin and reviewer | Email review | Checked | Checked | Solved message | Live sending not run |
| /app#/draft/{id} | Admin and reviewer | Canonical draft | No fixture | No fixture | Shared controls and shell | No canonical draft fixture in browser data |
| /app#/suppliers and /app#/suppliers/{id} | Admin and reviewer | Directory and detail | Checked | Checked | Directory and existing supplier detail | No destructive action exercised |
| /app#/notifications | Admin and reviewer | Activity | Checked | Checked | Loaded feed | Simulated network failure not exercised |
| /app#/settings | Admin and reviewer | Section index and panels | Checked | Checked | Section focus, reset dialog opened and dismissed | No data was cleared |
| /app#/supplier and /app#/supplier/databases | Admin and reviewer | Integrations | Checked | Checked | Connection overview | Live OAuth and write controls not exercised |
| /app#/supplier/actions, /app#/supplier/quotations | Admin and reviewer | Collection redirects | Shared view checked | Shared view checked | Existing redirect targets retained | Redirect paths not individually exercised |
| /app#/supplier/agent, /app#/shipments, /app#/queue | Admin and reviewer | Redirects | Checked | Checked | Assistant and Mailbox redirects | Live model request not sent |
| /app#/missing-page | Admin and reviewer | Workspace error | Checked | Checked | Unknown route shown in workspace shell | HTTP-level 404 and offline pages are outside the hash router |

Browser verification used Chromium with the local admin account. Reviewer access and server-side permission boundaries were checked by the existing API suite. The project has no dedicated account, team, registration, password recovery or map routes.

daisyUI 5.7.50 remains the component library. The existing shared design stylesheet contains layout, semantic color tokens, the restrained workspace glow and motion, plus responsive sizing. The build emits two optimizer warnings from daisyUI's generated join rules. The app retains a text and evidence preview for real freight data. The reference's map and medical interface were not reproduced.
