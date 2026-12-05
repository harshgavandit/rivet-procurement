# Rivet Procurement

Rivet helps procurement teams turn purchase requests and supplier quotes into approved purchase orders. It reads quotations, works out the full landed cost, compares suppliers, and shows which company policies apply. A reviewer approves the chosen quote before a buyer can issue the order. All demo records are fictional.

## Video walkthrough

The seven-minute walkthrough shows a request from draft to purchase order, including the quote that tries to sway the recommendation. The final chapters show policy citations, AI usage, and the design decisions behind the app. The MP4 includes narration, English captions, and chapter markers. [Watch or download the walkthrough](docs/rivet-procurement-demo.mp4).

## Run locally

You need Git and Docker Desktop with Docker Compose.

```powershell
git clone https://github.com/harshgavandit/rivet-procurement.git
cd rivet-procurement
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
```

Open [Rivet locally](http://127.0.0.1:8188). The first startup creates and seeds the database. The bootstrap container finishes after setup. The web, API, worker, and database stay running.

The app works with the built-in demo data when the API key is blank. For live document extraction and semantic search, set `OPENAI_API_KEY` and `OPENAI_MODEL` in your local `.env` before starting Compose. Keep that file local. Startup refreshes policy search when you switch between demo and live modes. Use `docker compose down` to stop the app and keep its data.

## Test logins

Choose a demo account on the sign-in screen or enter an email below. All seeded accounts use the synthetic password `Rivet-demo-2026!`.

| Role | Email | What to try |
| --- | --- | --- |
| Employee | `employee@meridian.example` | Draft and submit a request |
| Procurement Manager | `buyer@meridian.example` | Upload quotes, run analysis, and issue an approved order |
| Approver | `reviewer@meridian.example` | Approve, reject, or return a request with a comment |
| Organization Admin | `admin@meridian.example` | Manage members, comparison weights, and purchasing rules |
| Super Admin | `platform@rivet.example` | Create organizations and their first admin accounts |

Use `buyer@keystone.example` or `buyer@larkspur.example` to explore another organization's workspace with the same password.

## Try the demo

1. Sign in as **Procurement Manager** and open **Hydraulic line overhaul** in **Purchase requests**. Three quotes are ready to process.
2. Select **Run analysis**. Open the flagged quote to see the embedded instruction, then compare its real price, delivery time, and payment terms with the other bids. The recommendation follows the comparison rules. Open a link under **Policy evidence** to check the source.
3. Sign in as **Approver**, open the same request, and select **Record review decision**. Approve an eligible quote after checking any cited requirements. You can send a quote back to the buyer or return the request to its author for edits.
4. Sign in as **Procurement Manager**. Select **Prepare purchase order**, then confirm issuance. The order shows the quote revision, prices, review history, and policy references.
5. Open **Knowledge base** and ask “What is the minimum payment term?” Follow the citation to the source. Open **AI operations** to see model usage, latency, and estimated cost.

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

## Decisions

| Choice | Why |
| --- | --- |
| One PostgreSQL database | It holds the records, policy search, and saved job progress. A separate search database or job broker would add more services to run. |
| A small job runner | The four steps are fixed and easy to follow in the app. A general agent framework would add moving parts for this workflow. |
| Application code calculates prices and checks rules | Reviewers can reproduce the numbers and see why a quote passed. A person approves the quote and a buyer explicitly issues the order. |
| Selectable text for PDF, TXT, and Markdown | Reviewers can verify citations against the original page. Image-only PDFs would also need OCR. |

## Tests

| Check | Result |
| --- | --- |
| Python and PostgreSQL tests | 28 passed. They cover tenant access, role permissions, quote validation, prices, approval, current delivery dates, duplicate confirmations, and recovery. |
| Browser tests | 6 passed in demo mode and 6 passed with live OpenAI. They cover the full purchase flow, return-to-author edits, policy citations, supplier comparison, mobile navigation, and administrator access. |
| Live AI evaluation | 25 scenarios passed, including the quote that tries to influence the recommendation and a purchase that needs an item-specific policy check. Each case records the expected result, what happened, latency, tokens, and estimated cost. |

See the [evaluation report](evaluation/RESULTS.md), [test commands](docs/TESTING.md), and [GitHub Actions runs](https://github.com/harshgavandit/rivet-procurement/actions).
