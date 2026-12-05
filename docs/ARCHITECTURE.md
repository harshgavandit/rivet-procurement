# Engineering notes

## A decision you can reconstruct

```mermaid
flowchart TB
    EMP["Employee submits request"] --> API["FastAPI · session, role and tenant checks"]
    BUY["Buyer uploads PDF, TXT or Markdown quotes"] --> API
    ADM["Admin uploads policies and guidelines"] --> API
    API -->|"Page text → chunks → embeddings"| DB[("PostgreSQL + pgvector<br/>Tenant RLS, document pages and workflow state")]
    API -->|"Queue transaction"| WORK["PostgreSQL worker<br/>Leases, checkpoints, retries and attempt history"]
    WORK --> EXT["Document extraction agent<br/>OpenAI structured output + source checks"]
    EXT --> CMP["Supplier comparison agent<br/>Decimal landed price + configurable scoring"]
    CMP --> POL["Policy verification agent<br/>Deterministic controls + cited evidence"]
    POL <-->|"Tenant-filtered vector + keyword retrieval"| DB
    POL --> HUMAN{"Independent human decision"}
    HUMAN -->|"Changes and reviewer comment"| BUY
    HUMAN -->|"Reject"| END["Record rejection"]
    HUMAN -->|"Approve eligible revision"| SNAP["Freeze quote, pricing and policy evidence"]
    SNAP --> CONFIRM["Buyer confirms proposal"]
    CONFIRM --> PO["Issue an idempotent purchase order"]
    API --> TOOL["OpenAI function selection<br/>Server validates arguments and role"]
    TOOL -->|"Authorized supplier lookup"| DB
    TOOL -->|"Policy search"| DB
    TOOL -->|"Read approved draft preview"| SNAP
    EXT --> TRACE["AI traces<br/>Latency, model, tokens, cost and error code"]
    POL --> TRACE
    TOOL --> TRACE
```

The request moves through draft, submitted, in review, pending approval, and a recorded decision. The worker state is persisted alongside the request lifecycle. A run snapshots its settings and records stage outputs and attempts. A failed policy call resumes at that stage. When a reviewer requests changes, the old execution and decisions stay available. The next run can reuse previously validated quotations and apply corrections from the new revision.

Workers claim jobs with `FOR UPDATE OF requests SKIP LOCKED`. The request row is the common lock for worker commits, review decisions, and order issuance. A lease expires after three minutes. The attempt number is checked before committing results, so a delayed worker cannot commit an obsolete attempt. Timed out or rate-limited provider calls get two automatic retries with exponential delays. Application or permanent provider errors enter a failed state with a generic error category. The buyer can resume from the failed stage. Changes to quotation data, stage outputs and order creation are transactionally committed.

## Ranking and money

The source supplier comes from the buyer's authorized supplier selection. The request's SKUs and quantities must match the quote exactly. Availability shows partial line coverage for the reviewer. The minimum comparison count refers to complete validated quotes from active distinct suppliers. The selected quote must also pass the budget, expected delivery, minimum payment, and maximum tax checks. The application re-checks the selected quote's delivery feasibility at approval time.

The subtotal is the sum of quantity multiplied by unit price. Sales tax is rounded once against the subtotal using decimal half-up rounding. Landed cost adds shipping to subtotal and tax. Estimated savings is the non-negative difference between the requested budget and the landed cost.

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
| Wrong organization | The authenticated session assigns the tenant context. Tenant SQL uses declared foreign keys, transaction-local scope, and forced row-level security. Employees see their own request records and associated workflow executions. Platform administrators provision workspaces without reading tenant purchasing data. |
| Injected instructions in a quote | Files enter the system as data. Clearly instruction-like lines are flagged and excluded from model inputs. Provider calls use structured extraction without tools. Commercial facts must be supported by literal evidence. Review is mandatory and deterministic controls decide eligibility and ranking. |
| Unfounded policy answer | The provider selects exact passages using request-local source numbers. The server checks every number against the retrieval result and every excerpt against the stored chunk. Links resolve to a tenant-guarded source viewer. The review result presents organizational rule settings and retrieved reading evidence. Policy documents do not silently alter the enforced settings. |
| Tool impersonation | Credentials and scope are resolved on the server before dispatch. Pydantic schemas reject unknown arguments. The registry offers three read operations. A buyer-only authenticated endpoint prepares a proposal and a separate confirmation endpoint issues the approved order. |
| Repeated or concurrent generation | A unique request constraint prevents multiple orders. Transactional confirmation checks proposal ownership and expiry, records the order, and returns the previously created ID on a replay. |
| Sensitive diagnostics | The AI log contains the operation, provider, model, timing, token usage, estimated price, and sanitized error code. Uploaded text and prompts are omitted from operational traces. |

Prompt matching is a signal for review. Document layouts can remain ambiguous even when a string appears in the source. Constrained operations, data-plane permission checks, deterministic eligibility, and independent review provide the decision boundaries.

## Tradeoffs for the assessment

- The worker and vector store share PostgreSQL. A durable queue in the same transaction avoids a dependency on a separate broker and the need to reconcile committed application records with published messages.
- Search uses a tenant-filtered exact vector scan and a full-text signal. The seed is small, and exact search makes isolation and ranking easy to verify. Larger tenant collections would benefit from benchmarking partition-aware indexing.
- Documents are stored as extracted page text to support stable citations. Uploads must have usable text. Image-only PDF OCR, multi-currency conversions, external supplier messaging, and ERP integration are outside this synthetic workspace.
- Demo accounts and PostgreSQL credentials are local assessment defaults. A deployment for real records would use HTTPS, managed secrets, restricted identity provisioning, network monitoring, and a document retention policy.
