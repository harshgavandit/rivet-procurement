# Rivet Procurement

Rivet is a multi-tenant procurement workspace for reviewing requisitions, comparing supplier quotes, checking company policy, and issuing purchase orders after human approval. All organizations, people, suppliers, documents, and transactions in the seed are fictional.

## Run locally

Install Docker Desktop with Docker Compose. The application works locally with synthetic data as soon as the services start.

```powershell
git clone https://github.com/harshgavandit/rivet-procurement.git
cd rivet-procurement
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
```

For live AI, set `OPENAI_API_KEY` and `OPENAI_MODEL` in your local `.env` before starting Compose. Leave the key blank for the credential-free demo. The authentication and database settings are preconfigured for local use.

Open [Rivet locally](http://127.0.0.1:8188) and select a synthetic account. Bootstrap initializes PostgreSQL, enables pgvector and seeds demo data. The web, API, database and worker continue running. Use `docker compose down` to stop the services and retain the database volume.

## Test logins

| Role | Seeded account | Main responsibility |
| --- | --- | --- |
| Super Admin | `platform@rivet.example` | Provision organizations and their first administrators |
| Organization Admin | `admin@meridian.example` | Manage membership, weights, and policy controls |
| Procurement Manager | `buyer@meridian.example` | Manage suppliers, process quotes, and issue approved orders |
| Employee | `employee@meridian.example` | Draft, attach evidence, and submit purchase requests |
| Approver | `reviewer@meridian.example` | Approve, reject, request corrections, or comment |

The seed password is `Rivet-demo-2026!`. `buyer@keystone.example` and `buyer@larkspur.example` access separate organizations. Seed inventory is 3 organizations, 22 users, 36 suppliers, 66 purchase requests, 84 quotations, 12 knowledge documents, and 21 purchase orders.

`AI_MODE=auto` uses OpenAI when `OPENAI_API_KEY` is configured. `AI_MODE=openai` requires the key and uses the configured `OPENAI_MODEL`. `AI_MODE=demo` uses a fixture parser and deterministic hashed vectors for credential-free testing. Live semantic search uses `text-embedding-3-small` and 256-dimensional pgvector storage. If you change modes on a seeded database, existing documents remain searchable by keyword. Re-index the knowledge base in the new embedding space to enable vector scoring for those documents.

Compose configures the local database and runtime accounts with demo defaults. No other external credentials are required. Set `RIVET_WEB_PORT` or `RIVET_DB_PORT` to change the loopback ports. The repository includes a blank-key `.env.example` and ignores local `.env` files.

## Walkthrough

1. Sign in as Procurement Manager. Open **Purchase requests**, then **Hydraulic line overhaul**. The request has three unprocessed quotations, including a Markdown quote that tries to direct the recommendation.
2. Select **Run analysis**. The comparison shows the landed total, delivery, net payment terms, individual score contributions, and policy checks. Open **Policy evidence** to inspect the cited documents. The third supplier's attempted instruction is flagged on its quotation.
3. Sign in as Approver, open the same request, and select **Record review decision**. Approve an eligible quote or request changes with a comment. A buyer can correct the extracted values, record the reason, and submit a new comparison.
4. Sign in as Procurement Manager again, prepare the purchase order, and explicitly confirm issuance. Inspect the approved revision, pricing, policy references, and approval history on the order. The seeded **CNC spindle bearing replacement** is already at the review step.
5. In **Knowledge base**, ask “What is the minimum payment term?” Open the citation to see the source page. In **AI operations**, inspect execution latency, model usage, token counts, estimated cost, and failed operations.

Example files are in [sample-data](sample-data/). A view of the API contract is available from FastAPI's `/docs` route on the API origin when running the development server directly.

## Architecture overview

| Layer | Decision |
| --- | --- |
| React and TypeScript | Vite builds the role-aware workspace. Nginx serves the browser app and proxies `/api` on the same origin. |
| FastAPI and PostgreSQL | API permissions are checked from a revocable session. The application connects as a non-owner PostgreSQL role. Tenant tables apply forced row-level security using a transaction-local organization ID. Composite keys enforce tenant ownership in joins and references. |
| PostgreSQL and pgvector | Document chunks retain document ID, page and part number. Retrieval ranks results using cosine similarity and English full-text search. Filtering happens inside PostgreSQL before excerpts reach OpenAI. |
| Custom stage orchestration | A separate worker leases eligible requests using PostgreSQL row locks. Stages are checkpointed in the same transaction as their outputs. Retry resumes the failed stage, and expired leases can be recovered after interruption. The attempted executions and errors remain visible in the timeline. |
| OpenAI Responses and embeddings | Structured responses provide candidate quotation fields, contract facts, and passage selections. The server validates fields and checks that evidence occurs verbatim in the uploaded source. Tool calls run through an allowlisted registry with role checks and input schemas. |
| Procurement controls | Application code uses decimal arithmetic for subtotal, sales tax, shipping, landed total, and savings. Quote completeness, active supplier status, budget, quoted delivery window, payment, and tax are decision gates. Supplier weights determine recommendation order after those gates. |
| Human approval and issuance | Approvers record an independent decision against one quote revision. Approval freezes the quote, pricing, policy configuration and citations. The purchase order preview is read-only. A buyer creates and confirms a short-lived proposal, with idempotent issuance. |

Read [the architecture diagram and engineering notes](docs/ARCHITECTURE.md) for the agents, tools, retrieval, workflow, scoring formula and approval boundaries. The [evaluation results](evaluation/RESULTS.md) show each expected outcome, observed result, latency, token count, and estimated cost.

## Decisions

| Chose | Skipped | Reason |
| --- | --- | --- |
| PostgreSQL for records, vectors and workflow checkpoints | A separate message broker and vector database | Tenant filters and transactions cover the document, decision and job data in one system. |
| A small custom state machine with durable stage attempts | LangGraph for this version | The fixed procurement workflow needs explicit checkpoints and lock ordering. A PostgreSQL worker makes those behaviors straightforward to inspect and test. |
| OpenAI for source-backed extraction, citations and tool selection | Model-generated prices or autonomous orders | Decimal calculations and configured controls are reproducible. Buyers and approvers remain accountable for commitments. |
| A text-first workflow using PDF, TXT and Markdown | OCR and multimodal extraction | Selectable text supports exact source matching and stable page citations within the assessment scope. |

## Verification

The [verification workflow](.github/workflows/verify.yml) runs the PostgreSQL integration suite and Chromium browser flows in CI using demo mode.

To run the full browser suite against an active stack:

```powershell
cd frontend
npm ci
npx playwright install chromium
npm run build
npm run test:e2e
```

To run the PostgreSQL integration suite and the acceptance evaluation separately, create two databases in the project container:

```powershell
docker compose exec db createdb -U rivet rivet_test
docker compose exec db createdb -U rivet rivet_eval
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt

$env:AI_MODE = 'demo'
$env:RIVET_RUN_POSTGRES_TESTS = '1'
$env:DATABASE_URL = 'postgresql://rivet_app:rivet-app-local@127.0.0.1:55438/rivet_test'
$env:BOOTSTRAP_DATABASE_URL = 'postgresql://rivet:rivet-local@127.0.0.1:55438/rivet_test'
.\.venv\Scripts\python -m pytest -q

$env:AI_MODE = 'openai'
$env:DATABASE_URL = 'postgresql://rivet_app:rivet-app-local@127.0.0.1:55438/rivet_eval'
$env:BOOTSTRAP_DATABASE_URL = 'postgresql://rivet:rivet-local@127.0.0.1:55438/rivet_eval'
.\.venv\Scripts\python -m evaluation.run
```

The evaluation uses only the synthetic seed and evaluation fixtures. It makes live API calls in OpenAI mode and writes Markdown and JSON results to the evaluation directory. Use `--output <directory>` to preserve an earlier run.

## Scope

The assessment uses USD, text PDFs, UTF-8 TXT and Markdown, a 2 MB upload cap, and up to eight supplier quotations per request. PDF uploads need a selectable text layer. The model receives bounded synthetic document text when OpenAI mode is enabled and Responses calls use `store=False`. Database-backed AI traces store operation metadata and token estimates. The system keeps document content, extracted fields and approval records in authorized tenant tables.
