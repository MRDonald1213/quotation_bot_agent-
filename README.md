# AI Freight Agent — local CLI + web app (Workflows A, B and C)

## Competition submission

- **Live demo:** [Open Freight AI Agent](https://pacifism-sister-camcorder.ngrok-free.dev/)
- **Health check:** [Demo status](https://pacifism-sister-camcorder.ngrok-free.dev/health)
- **Public source download:** [Download the complete code and submission archive](https://pacifism-sister-camcorder.ngrok-free.dev/static/source.zip)
- **Public demo video:** [Watch the 30 fps demo](https://pacifism-sister-camcorder.ngrok-free.dev/static/demo.mp4)
- **Judge setup, demo walkthrough, and local run guide:** [docs/JUDGE_SUBMISSION.md](docs/JUDGE_SUBMISSION.md)
- **Presentation and demo video:** see the `submission/` folder.
- **Complete source archive:** [Download the clean code and submission bundle](https://pacifism-sister-camcorder.ngrok-free.dev/static/source.zip). It contains the code, run documentation, slides, and video, without Git history, local databases, OAuth files, or environment secrets.
- **Public code repository:** not published yet. The configured GitHub repository is private and its old Git history contains supplier contact addresses. Do not change that repository's visibility; publish the clean source archive to a new public repository instead. GitHub account authorization is not available in this workspace.

Judge login details are shared separately and are deliberately omitted from this repository. The live reviewer account is read-only and uses synthetic quotations only.

Local-first command-line application that imports freight quotation documents/emails,
classifies them, extracts structured quotation data **with source evidence**, validates
it, persists it to SQLite, and reports data gaps that block fair carrier comparison.
It automatically creates two grouped clarification draft types after processing a quote: supplier confirmation for uncertain values and missing-information requests for absent required values. Supplier replies update the original quotation proposal and preserve reply evidence. The app compares quote details deterministically and explains incompatible currencies, pricing bases, or missing evidence.

Implements **Workflow A** of `Freight_AI_Agent_Technical_Specification_CLI_MVP.docx`
(§5): create shipment → import document → local text extraction + provenance →
PydanticAI classification → extraction agent → domain validation → quote + field
evidence persisted → gap analysis → CLI display of quote, confidence and gaps.

## Requirements

- Python 3.11+
- A model endpoint: local Ollama is the default, or an explicitly configured
  OpenAI-compatible Chat Completions endpoint. The provider and model are selected
  through server environment variables; the application never silently switches providers.

## Installation

```bash
python3 -m pip install -e .
cp .env.example .env          # configure a remote model key, or local OLLAMA_MODEL
freight init                  # creates data/workspace, SQLite schema (versioned)
freight health                # SQLite + selected model provider + parser capability check
freight review                # local web app on http://127.0.0.1:8765/
```

`pip install -e .` also installs the web stack (FastAPI, Uvicorn, python-multipart); the
page itself needs no Node or bundler. With Ollama, inference can stay local; with a remote
provider, the server sends model prompts and parsed quotation text to that explicitly
configured endpoint. CLI and browser use the same provider and shared services.

## v2 Usage

**Current workflow:** The app uses one canonical `mock_data/Supplier_Master_Database.csv` for supplier and quotation rows. It ships with the schema header only; supplier and quotation records enter after a human-approved import. Inbound quotation email is classified and parsed, matched to this master, and extracted against its schema. Complete proposals require approval and a separate import. Supplier email drafts are grouped by uncertain versus missing fields, and sending requires explicit human approval. If a supplier reply leaves the exact fields asked about unresolved, a detailed follow-up draft is prepared. Legacy supplier-performance columns are optional metadata only.

### Gmail OAuth setup (optional)

1. In Google Cloud Console, create an OAuth 2.0 Web application client.
2. Add `http://127.0.0.1:8765/api/gmail/oauth/callback` as an authorized redirect URI.
3. Enable the Gmail API and set the application status according to Google's verification requirements.
4. Download the client-secrets JSON outside browser-visible directories and configure `.env`:

```bash
GOOGLE_OAUTH_CREDENTIALS_PATH=/absolute/path/to/client_secret.json
GOOGLE_OAUTH_TOKEN_PATH=./data/google-oauth-token.json
```

The application requests `gmail.readonly` and `gmail.compose`. Synchronization never sends email.
Refresh tokens are stored only in the protected token file. Email sends require an explicit approved Gmail Draft Review action, exact content approval, confirmation, and an idempotency key.

### 1. Clone and enter the repository

```bash
git clone <public-repository-url>
cd <public-repository>
```

Until the clean source archive has been published to a new public repository, download the archive linked above, extract it, then run the commands from the extracted repository root.

If you already cloned the repository, open a terminal at its root and continue with the environment setup below.

### 2. Create a local environment

Python 3.11 or newer is required. A virtual environment is recommended:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e '.[dev]'
cp .env.example .env
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` instead.

Provider selection is automatic. With no model API key, the application uses Ollama:

```dotenv
OLLAMA_MODEL=<your-installed-model>
OLLAMA_BASE_URL=http://localhost:11434/v1
```

To select a remote or self-hosted OpenAI-compatible Chat Completions endpoint, set a non-empty
model API key along with its API base URL and model identifier. The app uses those settings
whenever the key is present; keep it in the server's `.env` only:

```dotenv
LLM_MODEL=<provider-model-id>
LLM_BASE_URL=https://api.provider.example/v1
LLM_API_KEY=<provider-api-key>
```

`OPENAI_API_KEY`, `OPENAI_BASE_URL`, and `OPENAI_MODEL` are also accepted as aliases.

Do not use a credential intended for another service (for example, ElevenLabs) as `LLM_API_KEY` or `OPENAI_API_KEY`.
The backend uses this key only for the selected model endpoint; it is never returned to the browser.

If no model API key is configured, start Ollama separately:

```bash
ollama serve
ollama list
ollama pull <your-installed-model>
```

The V2 CSV connection and schema preview do not require a model endpoint. Quotation processing
requires the provider and model selected in `.env` to be available.

### 3. Initialize and run the app

```bash
freight init
freight health
freight review
```

Open `http://127.0.0.1:8765/` to go directly to the welcome page at `/welcome`. Choose **Sign in** to access the workspace at `/app`. To choose another port or prevent browser
launching, run:

```bash
freight review --port 8801 --no-open
```

Stop the server with `Ctrl-C`.

### 4. Use the single supplier master

The canonical source file is `freight-agent/mock_data/Supplier_Master_Database.csv`. It holds supplier attributes and quotation details in one table, with one row per Supplier_ID + Quotation_ID. A supplier may therefore have a supplier-only baseline row and multiple separate quotation rows. Approved new offers append as new rows; they do not replace earlier quotes.

The file contains the header only; it has no seeded supplier or quotation rows. Approved new offers append as new rows and do not replace earlier quotes. Legacy OTD and Billing Accuracy values are optional supplier metadata; they are not requested from quotations or used in quote comparisons. Do not create or connect additional supplier CSV databases. The Connections page exposes the single canonical master and Gmail.

### 5. Receive and process a quotation

Set `APP_TIMEZONE` to an IANA time zone such as `Asia/Shanghai` to control the arrival day assigned to newly processed quotations. It defaults to UTC.

1. Connect Gmail and choose **Receive messages**. Messages are classified before quotation details are extracted.
2. Relevant emails and supported attachments are parsed automatically.
3. The app matches the quotation to the canonical supplier master, then extracts quotation fields from the master schema.
4. Each extracted value retains its confidence and source evidence. Green is at least 70% with grounded evidence and no conflict; yellow is uncertain or contradictory; red means required information is missing; not-applicable is separate.
5. Review complete records, approve them, and separately import them into the single master. If fields are uncertain or missing, review the automatically created supplier-confirmation and missing-information drafts first.

Supplier reply extraction updates the original quotation proposal, recalculates confidence and preserves the reply excerpt. Any unanswered questions remain open and can produce a refreshed draft.

A short affirmative reply can confirm a single evidenced value in an unchanged, sent confirmation question. The sender, mailbox, thread, proposal and timing must agree. The original evidence is retained alongside the question and answer. Common affirmations such as “Salam, bəli” work without a model request. Other languages use the configured model for intent and explicit values. Missing facts, multiple questions and ambiguous answers still require clarification or review. Confirmation does not approve, import or send anything.

The workspace language selector saves English, Azerbaijani or Russian for subsequent RFQs and background clarification generation. Changing language also updates unchanged local clarification templates. Saved edits, Gmail drafts, sent messages, approved drafts, existing RFQs and original evidence are preserved. A URL language override alone changes the display only.


### 6. Compare quotation records

The **Comparison** page shows quotation rows from the canonical master and groups only compatible offers. Price comparisons require a matching route, transport mode, cargo, fuel, equipment, currency, and pricing basis, plus an unexpired validity date. The page displays delivery time, surcharges, extra charges, included and excluded services, payment terms, validity, Incoterms, insurance, evidence, and source status. The shipment comparison remains available for reviewed SQLite quotations and reports fastest documented transit and other evidence-backed highlights.

The regular application starts with an empty supplier master. `scripts/workflow_demo.py` is an isolated synthetic walkthrough and does not populate the regular application database.

### 7. Manage draft messages

Open **Notifications** or **Drafts** to review clarification emails. Supplier-confirmation drafts contain uncertain candidate values and reasons; missing-information drafts request required values that were not in the quotation. Save edits, approve the exact content, enter your current Freight account password, then click the send action. Drafts can be discarded. No email is sent automatically.

### 8. Supplier directory

The **Suppliers** page reads from the canonical master and presents supplier information alongside its quotation examples. Quote examples can be compared from the master data; supplier performance is not ranked.

### 9. Relevant API checks

The local API is available only on the bound local server. Useful checks include:

```bash
curl http://127.0.0.1:8765/api/supplier-databases
curl http://127.0.0.1:8765/api/comparison/supplier-master
curl http://127.0.0.1:8765/api/status
```

Supplier quotations from the single canonical file can be inspected through:

```bash
curl http://127.0.0.1:8765/api/supplier-master
curl http://127.0.0.1:8765/api/comparison/supplier-master
```

No additional supplier CSV connection is created; the app manages one canonical master file.

## Sample workflow (Workflow A)

`freight intake add` classifies, extracts, validates and resolves the route in one
step, so the normal path is two commands per document. Wherever a command takes a
shipment or intake ID you may write `last` instead — it means the most recently
created record, so no ID ever has to be copied.

```bash
# 1. import a quotation file (.txt .eml .pdf .docx .xlsx .csv); the route is
#    matched to an existing shipment or proposed for approval automatically
freight intake add tests/fixtures/sample_quotes/quote_a_ocean_allline.txt
freight intake add ~/Downloads/Freight_Quotation.docx
freight intake add some_quote.eml --source email

# 2. approve a newly proposed route (shows origin/destination/cargo first)
freight shipment review                # pending proposals
freight shipment approve last -y
freight shipment edit last --origin "Rotterdam, Netherlands"   # correct a proposal

# 3. inspect / re-run
freight intake show last               # classification verdict + reason
freight intake process last [--dry-run] [--force]
freight gaps last                      # per-quote gaps, severity, questions
freight quote show <quote-id>          # quote + confidence + evidence
freight comparison last                # cross-carrier comparison + recommendation

# 4. utilities
freight config show
freight db backup <path>               # consistent backup via SQLite backup API
```

Duplicate imports are detected by SHA-256 and blocked; re-run with
`--on-duplicate skip|reprocess`. A low-confidence classification is retried once
automatically before a human review is requested.

## Local web interface (one app for workflows A, B and C)

```bash
freight review                        # serves and opens http://127.0.0.1:8765/
freight review --port 8801 --no-open  # different port, no browser launch
```

`freight review` runs the same application the CLI uses: a FastAPI backend that calls the
existing services (`services/intake`, `services/extraction`, `services/review`,
`services/shipments`, `services/clarification`, `services/comparison`) plus a plain
HTML/CSS/JS page served by the same process (no React and no Node/npm requirement to run it). There is no
second data layer and no business logic in the routes or in the browser — every button maps
to a service the CLI already calls, so validation, versioning and the audit trail are
identical whichever way you work. Stop the server with Ctrl-C.

The UI stylesheet uses Tailwind CSS and daisyUI. The compiled stylesheet is checked into
the project and served directly, so running the app needs no frontend toolchain. To rebuild
it after changing UI classes, run `bash scripts/build_css.sh`; this downloads and caches the
Tailwind standalone executable in `.tools/` and compiles the vendored daisyUI plugin without
Node.js or npm. The existing Freight green color theme is retained.

Pages: **Dashboard** (real counts from the database only), **Documents** (drag-and-drop
multi-upload, filters, duplicate handling), the split-pane **Document review workspace**
(document text on the left; extracted fields, evidence, confidence, gaps and clarification
questions on the right), **Review queue**, **Quotations & shipments**, **Comparison**,
**Clarification drafts** and **Settings / system status** (schema version, selected model-provider
reachability, configured model, size and extension limits, database and workspace paths).

Approved data is written to the database in a deliberately separate step:

1. **Approve review** — records the human decision on the extracted quotation. Nothing is
   committed to the operational tables yet; the quotation stays at `approved`.
2. **Import approved results** — refused until step 1 happened. The button first shows a
   preview listing exactly which records will be created or updated, then writes them. Clicking
   it again returns `already_imported` and creates nothing: the import is idempotent, and
   re-approving or rejecting after an import is refused. **Reject** keeps the quotation at
   `rejected` for the audit trail; nothing is silently discarded.

Safety bounds enforced by the server, not the page:

- bound to `127.0.0.1`; cross-origin state-changing requests are rejected (403);
- the browser talks only to this backend and never calls a model provider directly; a non-empty
  model API key selects the configured OpenAI-compatible endpoint, while the absence of that key
  selects local Ollama. A remote endpoint failure never triggers a runtime provider switch;
- file extensions, `MAX_FILE_SIZE_MB` and parser limits are checked server-side; oversize or
  unsupported uploads are rejected per file, the rest of the batch still imports;
- document text is displayed as escaped data and is passed to the model only inside the
  `<UNTRUSTED_DOCUMENT>` boundary, so instruction-like text in a file cannot steer the agent;
  macros, scripts and embedded links are never executed;
- LLM work runs in a background job per document (the page polls `/api/jobs/{id}`), so a slow
  model never blocks the UI, and a failed job is reported instead of guessed;
- nothing is sent anywhere: drafts can be approved and exported to a local `.txt`/`.eml` file
  only, and no email, ERP write or other external request is automated;
- responses carry previews and evidence snippets, not full document bodies, and secrets are
  never logged.

First end-to-end path (the whole flow in one sitting):

1. `freight init` once, then `ollama serve` in another terminal (and `ollama pull <model>`,
   with `OLLAMA_MODEL=<model>` in `.env`).
2. `freight review` → **Documents** → drag `tests/fixtures/sample_quotes/quote_a_baltic_lines.txt`
   (or a real `.docx`/`.pdf`/`.xlsx`/`.eml`) in → **Run processing**. A second file of the same
   content is reported as a duplicate with skip/reprocess options.
3. When the job finishes, open the document: the **Review workspace** shows the source text next
   to the extracted fields, each with its verbatim evidence, confidence, the open gaps and the
   generated clarification questions. Accept or reject individual evidence rows, and waive a gap
   with a reason if the carrier will not answer it.
4. If the route is new, approve or correct the proposed shipment in the same pane.
5. **Approve review**, then **Import approved results to database** and confirm the preview.
6. **Quotations & shipments** → open the shipment → **Comparison**: totals, unknown costs and
   caveats come from the deterministic Python service (no browser arithmetic, no currency
   conversion without an explicit `FX_RATES_JSON` rate); export the report as markdown, JSON or
   CSV.
7. **Clarification drafts** lists the auto-generated drafts for the gaps that still matter;
   approve and export one — sending stays a human action outside this app.

### Troubleshooting

- `cannot start the review app on port 8765` — the port is taken; use `--port 8801`, or a
  previous `freight review` is still running (find it with `lsof -i 8801` and stop the old one
  with Ctrl-C in its terminal).
- Settings page shows the selected provider unavailable, or a job fails with a model error —
  run `freight health`; without a model API key, confirm `ollama serve` and `OLLAMA_MODEL`;
  with a model API key, check `LLM_BASE_URL` and `LLM_MODEL` on the server. A configured remote
  provider error does not silently switch to local inference.
- Upload rejected as unsupported/oversize — the file type must be one of the extensions listed
  on the Settings page and the file must be under `MAX_FILE_SIZE_MB` in `.env`; raise the value
  and restart the app if the real documents genuinely need more.
- "Duplicate" banner on upload — the content hash already exists in the database; choose
  *skip* to reuse it or *reprocess* when the previous attempt was wrong (a new intake record is
  created and the old quotation version is kept).
- Data lives outside the code: SQLite at `data/freight.db`, imported copies and exports under
  `data/workspace/`. `freight init` migrates the schema in place (v4 adds review/import
  state, v5 adds supplier database connections and CSV schema metadata);
  `freight db backup <path>` takes a consistent copy. `data/` and `.env` are git-ignored — never commit them.

## Clarification loop (Workflow B)

Run `freight init` once after upgrading: schema v2 adds clarification/reply tables and
baselines existing quotation history without deleting data.

Quote processing already creates questions and drafts for material gaps; supplier
reply import automatically extracts grounded updates, preserves unchanged facts,
recalculates costs and gaps, and creates any remaining follow-up drafts.

```bash
freight questions generate <shipment-id>  # also prepares drafts for existing quotes
freight questions list <shipment-id>
freight email list <shipment-id>
freight email show <draft-id>
freight email edit <draft-id>             # opens a local editor; approval is reset
freight email approve <draft-id>          # explicit human confirmation; never sends
freight email export <draft-id> --format eml --to carrier@example.com
freight reply import <shipment-id> reply.eml
freight reply import <shipment-id> reply.txt --quote <quote-id>
freight quote history <quote-id>
```

`questions generate` and `reply import/reprocess` support `--dry-run`; no database
updates, imported file copies, or exports are created. An ambiguous reply association
shows candidate quotations and requires selection (or `--quote` non-interactively).
Failed reply extraction leaves the previous quote intact and the reply available for
`freight reply reprocess <reply-id>`. Drafts for old quote versions cannot be exported;
editing any draft/question invalidates approval. Export creates a new local `.eml`
or `.txt` file only, with no attachments, never overwriting an existing file.

## Command behaviour and design rules (from the spec)

- **LLM output is untrusted** until Pydantic schema validation *and* a domain
  validator (currency codes, monetary values, dates, impossible values, evidence
  grounding) pass. Failures after bounded retries mark the item `needs_review` /
  `failed` — never invent a result.
- **Evidence**: every extracted field carries the source filename, page/sheet,
  verbatim snippet and confidence. Fields extracted without a verbatim-grounded
  snippet are flagged for review (`freight quote show`).
- **No LLM arithmetic**: `total_known_cost` is computed deterministically and only
  sums charges confirmed as additional, numeric, in the quote currency, and not
  already included in the base price. An unpriced mandatory charge blocks the
  total and the quote is `incomplete` — it is never treated as zero.
- **Unknown is None, not guessed**; no currency conversion without explicit FX data.
- **Prompt injection safety**: document text is delimited as
  `<UNTRUSTED_DOCUMENT>` data and the system prompts forbid following instructions
  inside it. A test fixture (`unrelated_newsletter.txt`) contains an injection
  attempt; classification is unaffected and, per spec, low-confidence/ambiguous
  items go to `needs_review` instead of being discarded.
- **Privacy**: with no model API key, Ollama keeps inference local. When a model API key selects a
  remote endpoint, parsed document text and prompts are sent to that configured provider;
  review its data retention terms before enabling it. `freight health` sends no document text.
  API keys stay server-side, logs mask email addresses, and imported files live in an explicit
  workspace directory the user can delete.
- **Human in the loop**: nothing is ever sent; `--force` overrides are audited;
  every status change is written to the `audit_events` table.
- Non-zero exit codes per failure class (2 config, 3 model, 4 LLM output,
  5 parsing, 6 duplicate, 7 validation, 8 not found).

## Repository layout

Per spec §14: `src/freight_agent/{cli,cli_commands,services,agents,parsers,domain,db}`,
plus `api/` (FastAPI app factory + background job runner) and `web/static/`
(`index.html`, `styles.css`, `api.js`, `app.js` — the plain page the backend serves; the
static files live inside the package, so `pip install -e .` and the wheel ship them with it).
Persistence: SQLAlchemy 2.x + SQLite (`PRAGMA foreign_keys=ON`), money stored as
text, timestamps ISO-8601 UTC, versioned schema in `schema_version`, indexes on
shipment IDs, intake hashes, carrier names, statuses, quote validity.

## Tests

```bash
python3 -m pip install -e '.[dev]'
python3 -m pytest -q              # unit + integration, no Ollama needed (FunctionModel double)
```

Coverage includes the LLM output contracts (schema validation, evidence grounding, prompt
injection boundaries, dry-run), the A/B/C regressions, and the web API: upload limits and
duplicate handling, job status, approve/import separation and idempotency, comparison rows
computed by the service, and the cross-origin rejection.

## Scope / limitations of this MVP

Workflows A (intake → quote), B (clarification loop) and C (cross-carrier comparison +
report export) are implemented, in the CLI and in the local web interface. ERP/TMS
integration and email sending remain out of scope — the app prepares and exports drafts,
a human sends them. Ambiguous intake classifications stop at `needs_review`;
`--force` records a human override. Replies without a unique explicit quotation
reference require a human selection; new reply facts without grounded evidence are
not used to overwrite confirmed fields. Charge matching uses exact normalized labels,
not fuzzy guesses. Unknown charges and currency mismatches remain unresolved.
Comparison never sums across currencies unless an explicit `FX_RATES_JSON` rate is
configured, never ranks expired/incomplete/scope-mismatched quotes, and the
recommendation is advisory — a human makes the final carrier decision.


## Updated quotation workspace

Set `ADMIN_USERNAME` and `ADMIN_PASSWORD` in the local `.env`, then run `freight review --no-open` and sign in with those values.
The horizontal navigation leads to Dashboard, Quotations, Comparison, Archived and Settings.
The existing colored visual style and rounded controls are preserved.

Receive documents from Quotations → Receive documents & link replies. Review extracted values and original evidence in the quotation workspace. Supplier matching runs against the one canonical Supplier Master Database; existing profile values stay separate from quotation evidence. Resolve missing information, supplier responses and conflicts, then approve and append each quotation as a new row in that same master.

Clarification draft review verifies recipient and exact text. Only approval plus account password verification and the Send click can deliver email. Editing requires fresh approval. Uncertain delivery is locked for an explicit Gmail Sent check before retrying.

Archive decisions preserve original sources, correspondence and history. Comparison shows exclusions and highlights deterministic price/speed results. Unknown currency, pricing unit, FX, expiry or risk information is never silently guessed.

New shared CLI operations: `freight quote approve`, `import`, `archive --reason`, `ask`, `answer`, and `resolve --reason`.

For a fully synthetic isolated demo, run `python3 scripts/workflow_demo.py` from this directory and open http://127.0.0.1:8767. It writes only under `video/demo-data/workflow-v9`, disables Gmail polling and never reads the production database. Model extraction still requires the configured model provider in a normal profile.

Legacy web access requires a session. Configure `ADMIN_USERNAME` and `ADMIN_PASSWORD` for the legacy workspace. `DEMO_LOGIN_ENABLED=true` enables the built-in shortcut only on a private legacy instance without configured admin credentials. The shortcut is disabled in company and public demo modes. Company accounts use the persistent registry and do not depend on either the legacy login or Gmail.

## Company pilot and guided demo

Install the application with Python 3.11 or later. From this directory, run:

```bash
python3 -m pip install -e '.[dev]'
GMAIL_BACKGROUND_ENABLED=false ENABLE_GMAIL_SEND=false COMPANY_PILOT_ENABLED=true freight review --no-open
```

- Open [Company setup](http://127.0.0.1:8765/company). Create a workspace, preview and apply the supplier and requirements templates, and finish setup to open the dashboard. Company setup persists in `COMPANY_PILOT_DIR`. Use a folder outside the existing company's data if staging a fresh pilot.
- Open [Explore Demo](http://127.0.0.1:8765/demo) for the credential-free walkthrough. Approve the sample draft, simulate sending it, apply the USD 650 reply, select an offer and download the reports. The customer preview illustrates markup and gross margin using the same selected cost. Press **Reset Demo** to replay.
- In a company workspace, create a freight request and use its reference in documents on a line such as `RFQ: RFQ-2026-001`. Matching source route and cargo must agree with the request. Review unmatched imported offers in **Freight requests**. Use **Assigned offers** to move an imported offer between compatible requests before either request has a decision for that date. Approve and import quotes as separate actions.

The pilot creates its SQLite registry and each company database on first use. It starts company workspaces empty. Back up the registry, company databases and supplier/source files together before moving or restoring a pilot. Existing review and import actions are preserved in the legacy workspace.

Each workspace has one owner. Registration creates an independent workspace. Setup ends after the AI and import preferences. Existing owner credentials and records remain valid. Former employee accounts cannot access the workspace, and their previous sessions are invalidated. Historical account links remain for audit purposes.

Company Gmail is disabled by default. The instance's model settings apply to company document processing. Set `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` to use the hosted OpenAI-compatible provider. Without an API key, configure `OLLAMA_BASE_URL` and `OLLAMA_MODEL`. The guided demo uses neither model. Read [Architecture](ARCHITECTURE.md), [Design](DESIGN.md), [the implementation plan](IMPLEMENTATION_PLAN.md) and [the delivery checklist](TASKS.md) for the audited boundaries and outstanding work.


### Connect company Gmail

1. Enable the Gmail API for a Google Cloud OAuth **Web application** client. Register the exact callback URL as an authorized redirect URI. For the local port 8765, use `http://127.0.0.1:8765/api/gmail/oauth/callback`. Open the app at that same origin. If the Google app uses external testing, add the dedicated mailbox as a test user. [Google server-side OAuth](https://developers.google.com/identity/protocols/oauth2/web-server)
2. Set `COMPANY_PILOT_ENABLED=true`, `COMPANY_GMAIL_ENABLED=true`, `COMPANY_GMAIL_REDIRECT_URI` and `GOOGLE_OAUTH_CREDENTIALS_PATH` in the server environment. Generate a key with `python3 -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` and store it privately as `COMPANY_GMAIL_TOKEN_KEY`. Preserve that key across restarts. Use `COMPANY_GMAIL_BACKGROUND_ENABLED=true` to poll company inboxes automatically. Leave the legacy `GMAIL_BACKGROUND_ENABLED=false` if you only want the company mailboxes to poll.
3. Start `freight review --port 8765 --no-open`. Sign in as the company owner and open **Settings → Open connections → Connect Gmail**. Optionally choose the first date to receive in the company's time zone. Reauthorizing the same mailbox preserves its original cutoff and deduplication history.
4. Use **Mailbox → Sync inbox** to run a manual check. For expired authorization, use **Sign in to Google again**. **Disconnect** removes the local encrypted credential and retains existing quotations. To revoke the grant on Google's side, remove the app from the mailbox owner's Google Account connections.

No schema migration is needed for this stage. The existing administrator workspace remains separate. Company Gmail defaults to `gmail.readonly`. Set `COMPANY_GMAIL_SEND_ENABLED=true` and restart to request `gmail.send` as well. The owner must choose **Sign in to Google again** for an existing read-only mailbox. The workspace owner can open a supplier draft, save changes, approve the exact message, enter their current Freight password and click **Send now**. Use **Check status** to look for the specific submission in Gmail Sent. A missing receipt keeps resending locked. A Gmail receipt confirms submission only. A definitive failure requires fresh approval. RFQs and customer offers remain simulated. External production use can require verification and a security assessment depending on how restricted data is handled. [Gmail scope classification](https://developers.google.com/workspace/gmail/api/auth/scopes)


### Company pilot acceptance checks

See the [implementation audit](docs/IMPLEMENTATION_AUDIT.md) for evidence, remaining limitations, scoring rules and a five-minute demonstration. Start locally with `freight review --port 8765 --no-open` from this directory. Open [the isolated demo](http://127.0.0.1:8765/demo) or [company accounts](http://127.0.0.1:8765/company). In the company pilot the approval queue, supplier history and Offers & RFQs are in the sidebar. Commercial delivery is a local simulation. The selected model provider receives text from live document processing. Only use authorized test records.

Keep real supplier files, CSV backups, Google credentials, local environment settings and the entire data directory out of public submissions. A directory named `mock_data` can contain actual quotation records.

### Password recovery

Choose **Forgot password?** on /company or visit /company?view=forgot.
For a dedicated sender, set `PASSWORD_RESET_FROM_EMAIL` and configure **one** provider.
Store secrets only in the hosting environment and deploy the saved settings together.

- **Google Apps Script** uses `PASSWORD_RESET_SCRIPT_URL` (the deployed HTTPS
  `/exec` URL) and `PASSWORD_RESET_SCRIPT_SECRET` (32 random bytes as 64 lowercase
  hex digits). Use the standalone project in `cloud/reset-mailer` with the service
  Gmail as owner. Set its Script Properties `SIGNING_KEY` to the same secret and
  `SENDER` to the same email address. Run `authorizeSender` as that user. Deploy
  a versioned web app executing as the deployer with anonymous HTTPS access.
  Keep project edit access private. The endpoint authenticates requests with HMAC,
  rejects stale requests and duplicate send nonces, and only sends a fixed reset template. It
  requires no Google refresh token from a recipient. To check readiness without
  sending, run `_script_request(settings)` from the password_reset service with
  server settings. Readiness checks MailApp quota and the shared
  limit of 20 send reservations per 180 seconds. Probes never reserve a slot.
  A failed delivery still counts against the owner's request allowance. Check the actual
  inbox separately. Re-authorize if permissions are revoked. After code changes,
  update the deployment to a new version. Never commit the URL or signing key.
- **Gmail API** uses `PASSWORD_RESET_GMAIL_REFRESH_TOKEN` from a dedicated mailbox.
  Use the web OAuth client configured in `GOOGLE_OAUTH_CREDENTIALS_PATH` (supplied
  by the pilot secret on Render). Authorize offline access for `openid`, `email`
  and `https://www.googleapis.com/auth/gmail.send` using a separately registered
  admin provisioning redirect and a trusted server-side OAuth flow. Exchange the
  one-time authorization code for a refresh token and store it as a hosting secret.
  The application's Gmail callback is reserved for pending workspace connections.
  The server verifies the Google address before each send. No mailbox read access
  or connection by the recipient is needed. External Google projects in Testing
  require reauthorization after seven days for this grant. Replace revoked or
  expired tokens and redeploy. Never commit a token or a Gmail password.
- **Brevo** uses `BREVO_API_KEY` and an address verified in Brevo.

With no sender settings, the original connected owner's Gmail path remains available.
Owners with an expired or disconnected grant need a dedicated sender for recovery.
Partial or conflicting settings disable recovery. A delivery failure never triggers
a second provider. Supplier email permissions and approvals remain separate.

The generic response protects account privacy. An eight-digit code becomes valid only
after the provider acknowledges the send. Apps Script signs the receipt after MailApp returns. Check the recipient inbox for delivery. Check application logs for `Password reset delivery failed`.
Allow 60 seconds between requests. Limits are five requests per hour and five guesses
per code. The latest code expires in ten minutes. A successful reset invalidates every
session for that account. It does not change the user's Gmail password.
