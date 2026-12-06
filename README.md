# Rivet Procurement

Rivet helps procurement teams turn purchase requests and supplier quotes into approved purchase orders. It reads quotations, works out the full landed cost, compares suppliers, and shows which company policies apply. A reviewer approves the chosen quote before a buyer can issue the order. All demo records are fictional.

## Video walkthrough

The eight-minute walkthrough follows a request from draft to purchase order in live OpenAI mode. It shows organization sign-in, quote processing (including a quote that tries to sway the recommendation and one with a competing price), the saved workflow stages, supplier scoring, separation of duties during approval and issuance, order cancellation, cited policy answers, AI usage and cost, and the architecture decisions. It explains how to request a replacement after cancellation. The MP4 includes chapter markers, English captions, and an AI-generated voice reading the [narration script](docs/demo-script.md). [Watch or download the walkthrough](docs/rivet-procurement-demo.mp4).

## Run locally

You need Git and Docker Desktop with Docker Compose.

```powershell
git clone https://github.com/harshgavandit/rivet-procurement.git
cd rivet-procurement
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
```

On macOS or Linux, use `cp .env.example .env` for the third command.

Open [Rivet locally](http://127.0.0.1:8188). The first startup creates and seeds the database. The bootstrap container finishes after setup. The web, API, worker, and database stay running.

The app works with the built-in demo data when the API key is blank. For live document extraction and semantic search, set `OPENAI_API_KEY` and `OPENAI_MODEL` in your local `.env` before starting Compose. Keep that file local. Startup refreshes policy search when you switch between demo and live modes. Use `docker compose down` to stop the app and keep its data.

## Test logins

Choose a demo account on the sign-in screen or enter an email below. For manual sign-in, enter the organization slug `meridian`, `keystone`, or `larkspur`. Leave it blank for the Super Admin account. All seeded accounts use the synthetic password `Rivet-demo-2026!`.

The same email can belong to different organizations. Each organization has its own account, password, and role. API sign-ins for tenant users include the workspace slug in the `organization` field.

| Role | Email | Organization slug | What to try |
| --- | --- | --- | --- |
| Employee | `employee@meridian.example` | `meridian` | Draft and submit a request |
| Procurement Manager | `buyer@meridian.example` | `meridian` | Upload quotes, run analysis, and issue an approved order |
| Approver | `reviewer@meridian.example` | `meridian` | Approve, reject, or return a request with a comment |
| Organization Admin | `admin@meridian.example` | `meridian` | Manage members, comparison weights, and purchasing rules |
| Keystone Manager | `buyer@keystone.example` | `keystone` | Explore Keystone's workspace |
| Larkspur Manager | `buyer@larkspur.example` | `larkspur` | Explore Larkspur's workspace |
| Super Admin | `platform@rivet.example` | Leave blank | Create organizations and their first admin accounts |

## Try the demo

1. Sign in as **Procurement Manager** and open **Hydraulic line overhaul** in **Purchase requests**. Three quotes are ready to process.
2. Select **Run analysis**. Open the flagged quote to see the embedded instruction, then compare its real price, delivery time, and payment terms with the other bids. The recommendation follows the comparison rules. Open a link under **Policy evidence** to check the source.
3. Sign in as **Approver**, open the same request, and select **Record review decision**. Approve an eligible quote after checking any cited requirements. You can send a quote back to the buyer or return the request to its author for edits.
4. Sign in as **Procurement Manager**. Select **Prepare purchase order**, then confirm issuance. The order shows the quote revision, prices, review history, and policy references.
5. Open **Knowledge base** and ask “What is the minimum payment term?” Follow the citation to the source. Open **AI operations** to see model usage, latency, and estimated cost.

Cancelling a purchase order returns the request to its author as a draft. The original order stays in the request's history. A replacement goes through submission, comparison, approval, and buyer confirmation again.

The seed includes 3 organizations, 22 users, 36 suppliers, 66 requests, 84 quotations, 12 knowledge documents, and 21 purchase orders. Try your own uploads with the [sample PDF, TXT, and Markdown files](sample-data/).

## Architecture overview

| Part | What it does |
| --- | --- |
| React + TypeScript | Shows each person the tools and records available to their role. |
| FastAPI | Checks who is signed in, where they belong, and what they can do. |
| PostgreSQL + pgvector | Keeps each organization's records and policy search separate. |
| Background worker | Reads documents, compares quotes, and checks policy. It saves each completed step so a retry can pick up where it failed. |
| OpenAI | Reads commercial terms, finds relevant policy passages, and picks from three read-only tools. |

See the [request-to-order and system diagrams](docs/ARCHITECTURE.md).

## Project layout

`frontend/` contains the React app. `backend/` contains the Python API, AI agents, order services, and database code.

| Location | What belongs there |
| --- | --- |
| [`frontend/src/app`](frontend/src/app) | Session flow, navigation, and styles. `frontend/src/main.tsx` starts React. |
| [`frontend/src/features`](frontend/src/features) | Purchase requests, suppliers, orders, knowledge, workflow, and administration screens. |
| [`frontend/src/shared`](frontend/src/shared) | HTTP client, shared types, hooks, and UI components. |
| [`backend/api`](backend/api) | FastAPI setup, resource routes, and request and error handling. |
| [`backend/agents`](backend/agents) and [`backend/ai`](backend/ai) | Extraction, supplier comparison, policy checks, and the shared OpenAI client and tools. |
| [`backend/services`](backend/services) and [`backend/domain`](backend/domain) | Authentication, orders, documents, policy retrieval, validated models, and pricing. |
| [`backend/db`](backend/db), [`backend/seed.py`](backend/seed.py), and [`backend/workflow.py`](backend/workflow.py) | PostgreSQL schema and tenant-scoped connections, synthetic seed data, and the background worker. |
| [`tests`](tests), [`frontend/e2e`](frontend/e2e), and [`evaluation`](evaluation) | Backend unit and PostgreSQL integration tests, Playwright journeys, and AI evaluations. |

Docker Compose and the [environment template](.env.example) live at the root. The frontend Docker image uses the [Nginx configuration](frontend/deploy/nginx.conf). The Python entry points are `backend.api:app`, `python -m backend.db`, `python -m backend.seed`, and `python -m backend.workflow`.

## Decisions

**What we chose**

| Choice | Why |
| --- | --- |
| One PostgreSQL database | It holds the records, policy search, and saved job progress. Row-level security on every tenant table means a missing `WHERE org_id` cannot leak data between organizations. |
| A small durable job runner | Four fixed steps with row locks, leases, and saved results per step. A buyer can resume from the failed step, and the history shows each attempt. |
| AI reads, code decides | The model extracts terms, finds policy passages, and picks read-only tools. Application code calculates prices, applies the rules, and ranks quotes, so reviewers can reproduce every number. |
| Evidence before trust | Rivet first checks the source for explicit commercial terms and competing amounts. In live mode, the model reads only the supported evidence passages. An uncertain layout, conflicting amount, or disagreement goes to a buyer for correction before the quote can be ranked. |
| Separate duties | The approver cannot be the author or the buyer who ran the analysis. The buyer who issues the order cannot be the approver. This also applies to organization admins, who hold both buyer and reviewer permissions. |

**What we skipped, and why**

| Skipped | Why |
| --- | --- |
| LangChain and LangGraph | The workflow is a fixed four-step pipeline that has to survive restarts and keep an audit trail. A framework graph would still need the same PostgreSQL state and locks, and would add a second source of truth. We call the OpenAI SDK directly with structured outputs and strict function tools. |
| A separate vector database or queue | One transactional store avoids reconciling job messages with committed records. pgvector exact search is easy to verify at this data size. |
| OCR for scanned PDFs | Citations must point at selectable source text. Image-only uploads are rejected with a clear message. |
| Multi-currency, supplier email, ERP export, SSO | These are outside this synthetic workspace. The order snapshot keeps everything needed to add an export later. |

## Tests

| Check | Where it runs | Result |
| --- | --- | --- |
| Python and PostgreSQL tests | Demo mode with a dedicated database | 77 passed. Coverage includes tenant sign-in and roles, ordinary quote details, competing amounts, approvals, order replacement, duplicate confirmations, and recovery. |
| Browser tests | Demo mode against Docker Compose | 6 passed. The suite follows a request through first issuance, cancellation, fresh approval, and replacement. It also covers supplier comparison, policy citations, mobile navigation, and administrator access. |
| Browser tests | Live OpenAI mode against Docker Compose | The same 6 tests passed using the configured OpenAI model. In a separate manual check, the admin could approve the buyer's run but was blocked from approving their own run and from preparing the order they had approved. The buyer could prepare it. |
| AI evaluation (offline) | `AI_MODE=demo` | 25 of 25 scenarios passed. Demo mode uses the fixture parser and hashed embeddings, so token and cost values are zero by design. |
| AI evaluation (live OpenAI) | `AI_MODE=openai` with a dedicated database | On December 6, 2026, 26 of 26 scenarios passed with `gpt-6-luna` and `text-embedding-3-small`. The run recorded 13,846 tokens at an estimated $0.00259716. The competing-price scenario stopped before a model call. |

See the [evaluation report](evaluation/RESULTS.md), [test commands](docs/TESTING.md), and [GitHub Actions runs](https://github.com/harshgavandit/rivet-procurement/actions).
