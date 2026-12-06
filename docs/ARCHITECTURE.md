# How Rivet works

## From request to purchase order

```mermaid
flowchart LR
    A["Employee submits request"] --> B["Buyer uploads quotes"]
    B --> C["Rivet reads, compares and checks policy"]
    C --> D{"Approver reviews evidence"}
    D --> E["Reject or return to buyer or author"]
    D --> F["Approve a quote"]
    F --> G["Buyer confirms purchase order"]
    G --> H["Cancellation returns request to draft"]
    H --> A
```

The request and order have separate sign-offs. A reviewer approves the supplier and quote revision. A buyer confirms the purchase order against that approved revision.

## System diagram

```mermaid
flowchart TB
    UI["React workspace<br/>Requisitions, quotations, policies and reviews"]
    API["FastAPI<br/>Checks identity, role and organization"]
    UI --> API

    subgraph WORKFLOW["Saved workflow steps"]
        direction TB
        WORK["Background worker<br/>Saves progress and retries failed steps"]
        EXT["Document extraction agent<br/>OpenAI structured output, parser cross-check and source checks"]
        CMP["Supplier comparison agent<br/>Total price and supplier scores"]
        POL["Policy verification agent<br/>Purchasing rules and source links"]
        WORK --> EXT --> CMP --> POL
    end

    subgraph SOURCES["Organization data and tools"]
        direction TB
        INDEX["Knowledge indexing<br/>Break documents into searchable passages"]
        SEARCH["Policy search<br/>Search within one organization"]
        TOOL["OpenAI function selection<br/>Supplier lookup, policy search and order preview"]
        DB[("PostgreSQL + pgvector<br/>Organization records, documents and search")]
        INDEX --> DB
        SEARCH --> DB
        TOOL --> DB
    end

    subgraph APPROVAL["Human approval and issuance"]
        direction TB
        HUMAN{"Independent human decision"}
        NO["Record rejection or request corrections"]
        SNAP["Save approved quote, prices and source links"]
        CONFIRM["Buyer confirmation<br/>Issue one active order per request"]
        HUMAN --> NO
        HUMAN --> SNAP --> CONFIRM
    end

    API --> WORK
    API --> INDEX
    API --> TOOL
    POL --> SEARCH
    POL --> HUMAN
```

Each run saves the rules it used, the result of each step, and any failed attempts. If the policy step fails, the buyer can retry it while keeping the earlier extraction and comparison. If a reviewer requests changes, the earlier run and comments remain available. The next run can reuse validated quotes and apply the new corrections.

The reviewer can return quotes to the buyer, or return the request to its author as a draft. The author can change items, budget, or delivery date and resubmit. A fresh comparison checks existing quotes against the updated request.

Preparing or issuing an order checks that the supplier is active and the approved delivery date is still reachable. A buyer can return an approved request to the author before issuance. The earlier approval stays in the history, and issuing an order requires a fresh approval.

Cancelling an issued or acknowledged order keeps its original order number and approval snapshot. The request returns to draft. Resubmitting it starts a new review, and a replacement receives its own order number. PostgreSQL permits at most one non-cancelled order on the request.

The worker uses PostgreSQL row locks so two workers cannot take the same job. It has three minutes to pick up a claimed job before another worker can recover it. Timeouts and provider rate limits get up to two automatic retries. A buyer can resume a failed job using the latest saved step. PostgreSQL commits quote changes and step results together.

## Ranking and money

The source supplier comes from the buyer's authorized supplier selection. The request's SKUs and quantities must match the quote exactly. Availability shows partial line coverage for the reviewer. The minimum comparison count refers to complete validated quotes from active distinct suppliers. The selected quote must also pass the budget, expected delivery, minimum payment, and maximum tax checks. The application re-checks the selected quote's delivery feasibility at approval time.

The subtotal is the sum of quantity multiplied by unit price. Sales tax is rounded once against the subtotal using decimal half-up rounding. Landed cost adds shipping to subtotal and tax. Estimated savings is the non-negative difference between the requested budget and the landed cost.

Quote amounts must match the right label or table column. If a stated grand total differs from the calculated total, the buyer must check and correct the quote. New analyses count delivery time from the day they run.

| Factor | Fraction of configured points |
| --- | --- |
| Cost | (Best eligible landed total + 1 USD) / (candidate landed total + 1 USD) |
| Delivery | (Shortest eligible lead time + 1 day) / (candidate lead time + 1 day) |
| Availability | Proportion of requested units supplied |
| Payment | Net days capped at 90, divided by 90 |
| Performance | 75% historical on-time rate and 25% normalized supplier rating |

Adding one unit keeps same-day and zero-cost offers well-defined. The score uses decimal arithmetic. Rounded score ties use landed cost, supplier name, and quote identifier in sequence. The final eligibility pass recomputes scores with eligible quotes as the comparison baseline. Disqualified quotations therefore cannot distort the tradeoff. The review UI shows component points, policy failures, contract conditions, and an original source link. An approver can award any eligible quote by leaving a review comment. The order keeps both the recommendation and actual selected quotation.

## Boundaries

| Risk | Control |
| --- | --- |
| Wrong organization | Sign-in uses the organization slug and email. Accounts in different workspaces can share an email without sharing passwords or roles. The authenticated session assigns the tenant context, and PostgreSQL applies row-level security. Platform administrators use a separate sign-in scope to provision workspaces. |
| Injected instructions in a quote | The full extracted source text remains available for review. The extraction model receives only recognized commercial passages and has no tools. A separate source check looks for competing amounts across every page, including text removed by the instruction filter. Quote comments are available to people in the workspace. |
| Unclear quotation pricing | Rivet checks the supported item and term layouts on the full document. Unrecognized amounts, conflicting terms, and model disagreements require correction before ranking. Unsupported layouts can be corrected by a buyer and still need an independent approval. Older, unissued approvals must go through the updated checks. |
| Unfounded policy answer | The app checks each quoted passage against the stored organization document. In live mode it also searches for policies specific to the request's department and items. If a cited requirement needs a closer look, the reviewer must verify it before approving. The issued order keeps those notes. Newly uploaded policies require a fresh analysis before an open review can be approved. The configured numeric rules still decide whether a quote is eligible. |
| Unapproved tool actions | The server checks the user's role and the tool inputs. The assistant can look up a supplier, search policies, or read an approved draft preview. The buyer uses a separate confirmation button to issue an order. |
| One person controlling a purchase | The request author cannot decide its review. The buyer who ran the analysis cannot approve it, and the approver cannot issue the order. Organization admins hold both buyer and reviewer permissions, so these checks apply to them too. Order status changes are added to the request history. |
| Two confirmations for one request | PostgreSQL allows one non-cancelled order per request. Repeating a confirmation returns the order originally issued by that proposal, even after it has been cancelled. |
| Stale credentials | The worker removes expired sessions and old rate-limit windows every ten minutes. |
| Sensitive diagnostics | The AI log contains the operation, provider, model, timing, token usage, estimated price, and sanitized error code. Uploaded text and prompts are omitted from operational traces. |

The highlighted instruction warning helps reviewers spot suspicious text. The worker applies the same pricing and policy rules to every offer. A reviewer can inspect the source and request a correction if a document is ambiguous.

## Tradeoffs for the assessment

- The worker and vector store share PostgreSQL. A durable queue in the same transaction avoids a dependency on a separate broker and the need to reconcile committed application records with published messages.
- Search uses a tenant-filtered exact vector scan and a full-text signal. The seed is small, and exact search makes isolation and ranking easy to verify. Larger tenant collections would benefit from benchmarking partition-aware indexing.
- The demo and live modes use different search indexes. Startup refreshes existing document entries and keeps the earlier entries available until the replacement succeeds.
- Documents are stored as extracted page text to support stable citations. Uploads must have usable text. Image-only PDF OCR, multi-currency conversions, external supplier messaging, and ERP integration are outside this synthetic workspace.
- Demo accounts and PostgreSQL credentials are local assessment defaults. A deployment for real records would use HTTPS, managed secrets, restricted identity provisioning, network monitoring, and a document retention policy.

## Where changes belong

- Start with `backend/api/routes/` for HTTP behavior such as upload forms, permissions, and response status codes. Cross-step operations such as issuing an order belong in `backend/services/`.
- The worker in `backend/workflow.py` runs and retries saved steps. `backend/services/workflow_state.py` loads and queues those steps. The agents in `backend/agents/` read documents, score quotes, and verify policy.
- `backend/ai/client.py` owns provider calls and their usage records. `backend/ai/tools.py` validates and dispatches the assistant’s three tools. `backend/services/knowledge.py` indexes and retrieves scoped passages and verifies citations.
- `backend/db/schema.sql` defines PostgreSQL tables, policies, and schema upgrades. `backend/domain/models.py` defines validated data and deterministic pricing. `backend/config.py` reads Python settings.
- `frontend/src/app/` joins the feature screens into one workspace. Put screen-specific UI in `frontend/src/features/` and move a component to `frontend/src/shared/` when multiple features use it.
