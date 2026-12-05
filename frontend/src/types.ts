export type Role = 'super_admin' | 'org_admin' | 'manager' | 'employee' | 'approver'
export type User = { id: string; org_id: string | null; name: string; email: string; organization: string | null; role: Role }
export type Scalar = string | number
export type RequestStatus = 'draft' | 'submitted' | 'in_review' | 'pending_approval' | 'approved' | 'rejected' | 'ordered'
export type Item = { sku: string; name: string; quantity: number }
export type QuoteLine = Item & { unit_price: string }
export type QuoteData = { currency: 'USD'; items: QuoteLine[]; tax_pct: string; shipping: string; delivery_days: number; payment_days: number; conditions: string[] }
export type Supplier = {
  id: string; name: string; category: string; email: string; contact: string; products: string[]
  on_time_pct: Scalar; rating: Scalar; payment_days: number; active: boolean
  quote_count?: number; historical_quotes?: { id: string; request_id: string; title: string; number: number; status: string; data: QuoteData | null; created_at: string }[]
}
export type Quote = { id: string; supplier_id: string; supplier: string; document_id: string; filename: string; status: string; data: QuoteData | null; alerts: string[]; revision: number }
export type Citation = { ref: number; document_id: string; title: string; page: number; part: number; excerpt: string }
export type Answer = { answer: string; citations: Citation[] }
export type PolicyNote = { reason: 'missing_evidence' | 'possible_conflict'; quote_id: string | null; citation: Citation }
export type Pricing = { subtotal: string; shipping: string; tax: string; total: string }
export type Candidate = {
  quote_id: string; supplier: string; score: number | null; pricing: Pricing | null; revision: number
  delivery_days?: number; payment_days?: number; availability_pct?: number; on_time_pct?: number
  components: Record<string, number>; eligible: boolean; checks: string[]; alerts: string[]; conditions?: string[]
}
export type Verification = {
  quotes: Candidate[]; recommended_quote_id: string | null; estimated_savings: string | null
  policy_evidence: Answer; settings: Settings; verified_quote_count: number; minimum_quotes: number
  policy_notes?: PolicyNote[]; checked_on?: string
}
export type Stage = {
  position: number; name: string; status: string; attempts: number; error: string | null
  started_at: string | null; finished_at: string | null; result: Record<string, unknown> | Verification | null
  attempt_history?: { attempt: number; status: string; error: string | null; started_at: string; finished_at: string | null }[]
}
export type Workflow = {
  id: string; request_id: string; title: string; number: number; status: string; created_at: string
  stage: number; stage_name: string; stage_status: string; attempts: number; error: string | null; stages?: Stage[]
}
export type History = { id: string; author_name: string; action: string; comment: string; created_at: string }
export type RequestRow = {
  id: string; number: number; owner_id: string; owner?: string; title: string; department: string
  priority: string; budget: Scalar; delivery_date: string; status: RequestStatus; items: Item[]
  created_at: string; updated_at: string
  workflow?: Workflow | null; quotes?: Quote[]; documents?: DocumentRecord[]; history?: History[]
  orders?: Pick<Order, 'id' | 'number' | 'status'>[]
}
export type DocumentRecord = {
  id: string; title: string; filename: string; kind: string; created_at: string; extraction_status: string
  chunks?: number; pages?: string[]; extracted?: { terms: { key: string; value: string; evidence: string }[]; conditions: string[]; instruction_flag: boolean }
}
export type Order = {
  id: string; request_id: string; title: string; number: number; status: string; supplier: string; total: Scalar
  savings: Scalar; created_at: string; snapshot?: Snapshot
}
export type Snapshot = {
  supplier: string; quote: QuoteData; quote_revision: number; pricing: Pricing; document: string; document_id: string
  policy_references: Citation[]; approval_history?: History[]; issued_by?: string
  policy_notes?: PolicyNote[]; policy_checked?: boolean
  request: { id: string; title: string; number: number; department: string; delivery_date: string }
}
export type TraceRow = {
  id: string; workflow_id: string | null; operation: string; model: string; provider: string
  input_tokens: number; output_tokens: number; latency_ms: number; estimated_usd: Scalar | null
  created_at: string; error_code: string | null
}
export type Metrics = {
  total_requests: number; active_suppliers: number; pending_approvals: number; approved_orders: number; in_review: number
  expenses: Scalar; savings: Scalar; ai_requests: number; tokens: number; ai_cost: Scalar
  processing_ms: Scalar; failed_ai: number; unpriced: number; ai_mode: 'openai' | 'demo'
  spend: { month: string; total: Scalar }[]; breakdown: { status: RequestStatus; count: number }[]
}
export type Settings = { weights: Record<'cost' | 'delivery' | 'availability' | 'payment' | 'performance', number>; minimum_quotes: number; minimum_payment_days: number; maximum_tax_pct: number }
export type Member = { id: string; name: string; email: string; role: Role; active: boolean }
export type Organization = { id: string; name: string; slug: string; members: number; created_at: string }
