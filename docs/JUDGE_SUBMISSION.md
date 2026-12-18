# Freight AI Agent — judge access and run guide

## Submission links

- **Live application:** [https://pacifism-sister-camcorder.ngrok-free.dev/](https://pacifism-sister-camcorder.ngrok-free.dev/)
- **Live health check:** [https://pacifism-sister-camcorder.ngrok-free.dev/health](https://pacifism-sister-camcorder.ngrok-free.dev/health)
- **Public source download:** [Download the complete source and demo package](https://pacifism-sister-camcorder.ngrok-free.dev/static/source.zip)
- **Public demo video:** [Watch the 5:17 demo](https://pacifism-sister-camcorder.ngrok-free.dev/static/demo.mp4)
- **Clean source archive:** [Download the clean source bundle](https://pacifism-sister-camcorder.ngrok-free.dev/static/source.zip)
- **Presentation, PDF, and demo video:** files in [`../submission/`](../submission/)

### Repository access status

The source archive is publicly downloadable from the demo link above. It contains the complete project code, this run guide, presentation files, and demo video, without Git history, local databases, OAuth files, or environment secrets. The configured GitHub repository is private and its historical commits contain supplier contact addresses. Do not make that repository public. The project owner still needs to publish the clean source into a new public GitHub repository so judges can browse and clone it. The public demo and source download are already available independently.

To publish safely, create a **new empty public repository** on GitHub, extract the clean source archive into a fresh folder, and run these commands from its root:

```bash
git init -b main
git add .
git commit -m "Prepare public judge submission"
git remote add origin https://github.com/<owner>/<new-public-repository>.git
git push -u origin main
```

Then verify the new repository in a signed-out browser and replace the repository placeholder in the README and this guide with its real URL. Keep the existing private repository private because its old history contains supplier contact data.

### Demo account

Open the live application URL and sign in with the judge account supplied separately by the project owner. Credentials are not stored in this guide, README, slide deck, video, or source code. If the sign-in details have not been issued, the owner must configure and distribute the reviewer account before judging.

The public instance uses a dedicated synthetic database and synthetic supplier records. Reviewer sessions can inspect the workspace, quotations, and comparisons. Gmail, email sending, import, and other administrator-only changes are disabled in public demo mode. No company mailbox or production database is exposed. The server-side model provider can be configured independently of Gmail; connecting a remote model does not enable live mailbox access.

## Two-minute demo path

1. Sign in with the separate judge account.
2. Open **Quotations** and inspect the sample offers and their extraction evidence.
3. Open **Drafts** to see how missing or uncertain fields become supplier questions.
4. Open **Comparison** and compare offers with compatible route, service scope, currency, and pricing basis.
5. Open **Supplier Agent** and try a suggested question. Answers use records in the synthetic register. The supplier directory currently uses deterministic record matching; an OpenAI key does not turn this particular lookup into unrestricted general chat.

The sample supplier names, prices, email summaries, and quotations are fictional. They demonstrate the workflow and are not market quotes.

## Run locally

### Requirements

- Python 3.11 or newer
- [Ollama](https://ollama.com) with a model installed locally for quotation classification and extraction
- macOS, Linux, or Windows with Python and Ollama available on the command line

No Node.js or npm is needed to run the web app. Tailwind and daisyUI styles are already compiled and included.

### Install and start

```bash
git clone <public-repository-url>
cd <public-repository>
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e '.[dev]'
cp .env.example .env
```

On Windows PowerShell, use `.venv\Scripts\Activate.ps1` instead of the `source` command.

Install Ollama, start its local service, and install a model that supports structured responses. In another terminal, pull the model you chose and copy its exact name from `ollama list` into `OLLAMA_MODEL` in `.env`:

```bash
ollama serve
ollama pull <model-name>
ollama list
```

Keep the Ollama service running. Confirm `.env` contains:

```dotenv
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=<exact-name-from-ollama-list>
# Leave both model API-key variables empty/unset to use local Ollama.
LLM_API_KEY=
OPENAI_API_KEY=
```

Then initialize and start the local app:

```bash
freight init
freight health
freight review
```

`freight health` should report Ollama and the configured model as available. The app opens at [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Stop the app with `Ctrl-C`; stop Ollama separately when finished. For a local-only evaluation, the default convenience login is `admin` / `1234`; set a private `ADMIN_USERNAME` and `ADMIN_PASSWORD` in `.env` if preferred. Never expose that default login to the internet.

To use a remote OpenAI-compatible service instead, configure a non-empty `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_MODEL` in `.env`. `OPENAI_API_KEY`, `OPENAI_BASE_URL`, and `OPENAI_MODEL` are accepted aliases. A model API key selects remote mode; when no key is present, the app uses Ollama. Remote model calls send the prompt and relevant document text to that provider. Keep the key out of the repository and browser code, and review the provider's data handling terms.

For a local extraction walkthrough, upload `tests/fixtures/sample_quotes/quote_a_baltic_lines.txt` from **Documents**, run processing, and inspect its classification, extracted fields, evidence, and gaps. The public demo's supplier directory assistant performs deterministic matching against synthetic records; the current assistant does not provide unrestricted general-purpose chat.

### Optional sample workflow

The normal supplier master starts with its schema header and no seeded offers. To explore a synthetic workflow without touching real mailbox data, run:

```bash
python scripts/workflow_demo.py
```

The demo helper uses synthetic data. Gmail OAuth is optional and is not needed for a local UI walkthrough. Do not configure Gmail for a judge environment unless the mailbox owner intentionally authorizes that connection.

For a local admin workspace, select **Settings → Open connections** to manage Gmail. If Google rejects the stored authorization, select **Sign in to Google again** and complete consent in the browser. The local callback uses `http://127.0.0.1:8765/api/gmail/oauth/callback`. In Settings, a remote model shown as **Endpoint reachable** has passed a catalog check. Run the synthetic pilot to verify that the endpoint also accepts inference requests.

### Run checks

```bash
python3 -m pytest -q
```

## System overview

Freight AI Agent classifies incoming quotation material before extraction, parses supported files locally, matches the offer to the configured supplier master, extracts schema fields with evidence, validates the values, and creates a reviewable proposal. Missing or uncertain facts remain visible and can generate clarification drafts. Comparisons use deterministic rules and keep incompatible offers separate. Import and email sending require explicit human actions. The CLI and browser use the same Python service layer.

## Availability and limits of the public demo

The public demo currently runs on the project owner's Mac through a managed local service and ngrok tunnel. The machine must stay powered on, logged in, and connected to the internet; availability is not guaranteed if that machine or tunnel stops. The health endpoint lets judges check whether the app is responding. The public reviewer account is intentionally read-only and uses synthetic data.
