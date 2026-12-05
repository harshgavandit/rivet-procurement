import { useState } from 'react'
import { ArrowLeft, ArrowRight, CheckCircle2, ChevronRight, ClipboardCheck, FileText, GitBranch, Play, Plus, Search, ShieldAlert, Sparkles, Trash2, Upload } from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { send, useResource } from './api'
import { RequestTable } from './dashboard'
import type { Item, Order, Quote, QuoteData, QuoteLine, RequestRow, Snapshot, Supplier, User, Verification, Workflow } from './types'
import {
  Badge, buyer, CitationLinks, code, currency, dateLabel, DocumentViewer, Empty, ErrorNotice, Field, FormActions,
  Hint, LinkButton, Modal, PageHeader, Panel, Pending, reviewer, submit, Success, titleCase, todayISO,
} from './ui'

const requestStates = ['draft', 'submitted', 'in_review', 'pending_approval', 'approved', 'rejected', 'ordered']
const blankItem: Item = { sku: '', name: '', quantity: 1 }
const accept = '.pdf,.txt,.md'

export function Requests({ user }: { user: User }) {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const status = params.get('status') || ''
  const result = useResource<RequestRow[]>(`/requests?status=${encodeURIComponent(status)}&q=${encodeURIComponent(query)}&limit=15&offset=${page * 15}`)
  return <>
    <PageHeader title="Purchase requests" description="Manage requisitions from draft through review and ordering."
      actions={user.role !== 'approver' && <Link to="/requests/new" className="button primary"><Plus size={18} /> New request</Link>} />
    <Panel className="table-panel">
      <div className="toolbar">
        <form className="search-control" onSubmit={(event) => { event.preventDefault(); setQuery(search.trim()); setPage(0) }}>
          <Search size={17} /><input aria-label="Search requests" placeholder="Search requests" value={search} onChange={(event) => { setSearch(event.target.value); if (!event.target.value) { setQuery(''); setPage(0) } }} />
          <button type="submit">Search</button>
        </form>
        <select aria-label="Request status" value={status} onChange={(event) => { setParams(event.target.value ? { status: event.target.value } : {}); setPage(0) }}>
          <option value="">All statuses</option>{requestStates.map((value) => <option key={value} value={value}>{titleCase(value)}</option>)}
        </select>
      </div>
      <ErrorNotice message={result.error} />{result.data ? <RequestTable rows={result.data} /> : !result.error && <Pending />}
      <div className="pagination"><span>Page {page + 1}</span>
        <button className="button secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
        <button className="button secondary" disabled={(result.data?.length ?? 0) < 15} onClick={() => setPage(page + 1)}>Next</button></div>
    </Panel>
  </>
}

export function RequestEditor() {
  const { id } = useParams()
  const resource = useResource<RequestRow>(id ? `/requests/${id}` : null)
  if (id && resource.error) return <ErrorNotice message={resource.error} />
  if (id && !resource.data) return <Pending />
  if (resource.data && resource.data.status !== 'draft') return <ErrorNotice message="Only drafts can be edited." />
  return <DraftForm key={id || 'new'} request={resource.data} />
}

function DraftForm({ request }: { request?: RequestRow }) {
  const [items, setItems] = useState<Item[]>(request?.items ?? [{ ...blankItem }])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const navigate = useNavigate()
  const save = async (form: FormData) => {
    setBusy(true); setError('')
    try {
      const row = await send<RequestRow>(request ? `/requests/${request.id}` : '/requests', {
        title: form.get('title'), department: form.get('department'), priority: form.get('priority'),
        delivery_date: form.get('delivery_date'), budget: form.get('budget'), items,
      }, request ? 'PATCH' : 'POST')
      navigate(`/requests/${row.id}`)
    } catch (cause) { setError((cause as Error).message) } finally { setBusy(false) }
  }
  return <>
    <Link className="back-link" to={request ? `/requests/${request.id}` : '/requests'}><ArrowLeft size={16} /> Purchase requests</Link>
    <PageHeader title={request ? 'Edit purchase request' : 'New purchase request'}
      description="Save a draft, attach supporting documents, then submit it to procurement." />
    <form className="stack editor" onSubmit={submit(save)}>
      <ErrorNotice message={error} />
      <Panel title="Request details"><div className="fields">
        <Field label="Request title" className="span-2"><input name="title" required maxLength={160} defaultValue={request?.title} /></Field>
        <Field label="Department"><input name="department" required maxLength={160} defaultValue={request?.department} /></Field>
        <Field label="Priority"><select name="priority" defaultValue={request?.priority || 'normal'}>
          {['low', 'normal', 'high', 'urgent'].map((priority) => <option key={priority} value={priority}>{titleCase(priority)}</option>)}
        </select></Field>
        <Field label="Estimated budget (USD)"><input name="budget" type="number" step="0.01" min="0.01" required defaultValue={request?.budget} /></Field>
        <Field label="Expected delivery date"><input name="delivery_date" type="date" min={todayISO()} required defaultValue={request?.delivery_date} /></Field>
      </div></Panel>
      <Panel title="Requested items" action={<button type="button" className="button secondary" disabled={items.length >= 30}
        onClick={() => setItems([...items, { ...blankItem }])}><Plus size={16} /> Add item</button>}>
        <div className="fields item-fields">{items.map((item, index) => <div className="item-row" key={index}>
          <Field label="SKU"><input required maxLength={40} pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,39}" value={item.sku}
            onChange={(event) => setItems(items.map((row, i) => i === index ? { ...row, sku: event.target.value } : row))} /></Field>
          <Field label="Item name"><input required maxLength={160} value={item.name}
            onChange={(event) => setItems(items.map((row, i) => i === index ? { ...row, name: event.target.value } : row))} /></Field>
          <Field label="Quantity"><input required type="number" min={1} max={1_000_000} value={item.quantity || ''}
            onChange={(event) => setItems(items.map((row, i) => i === index ? { ...row, quantity: Number(event.target.value) } : row))} /></Field>
          <button type="button" className="icon-button" aria-label={`Remove item ${index + 1}`} disabled={items.length <= 1}
            onClick={() => setItems(items.filter((_, i) => index !== i))}><Trash2 size={17} /></button>
        </div>)}</div>
      </Panel>
      <FormActions label="Save draft" busy={busy} onCancel={() => navigate(request ? `/requests/${request.id}` : '/requests')} />
    </form>
  </>
}

export function WorkflowTimeline({ workflow }: { workflow: Workflow }) {
  return <div className="timeline">{workflow.stages?.map((stage) => <div className="timeline-row" key={stage.position}>
    <span className={`step-dot ${stage.status === 'succeeded' ? 'complete' : ''}`}>{stage.status === 'succeeded' ? <CheckCircle2 size={15} /> : stage.position + 1}</span>
    <div><strong>{titleCase(stage.name)}</strong>
      <small>{stage.error ? titleCase(stage.error) : stage.attempts ? `${stage.attempts} attempt${stage.attempts > 1 ? 's' : ''}` : stage.status === 'waiting_review' ? 'Waiting for an authorized reviewer' : ' '}</small>
    </div><Badge status={stage.status} />
  </div>)}</div>
}

type DialogName = 'document' | 'quote' | 'correct' | 'decision' | 'order' | 'return_approved'
type Proposal = { id: string; approved: Snapshot }

export function RequestDetail({ user }: { user: User }) {
  const { id } = useParams()
  const resource = useResource<RequestRow>(`/requests/${id}`, 2500)
  const row = resource.data
  const canBuy = buyer(user.role)
  const [dialog, setDialog] = useState<DialogName | null>(null)
  const [source, setSource] = useState<{ id: string; page: number } | null>(null)
  const [quote, setQuote] = useState<Quote | null>(null)
  const [action, setAction] = useState('approve')
  const [selectedQuote, setSelectedQuote] = useState('')
  const [proposal, setProposal] = useState<Proposal | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const suppliers = useResource<Supplier[]>(dialog === 'quote' ? '/suppliers?active=true' : null)
  const navigate = useNavigate()
  if (!row) return resource.error ? <ErrorNotice message={resource.error} /> : <Pending />
  const path = `/requests/${row.id}`
  const editing = row.status === 'draft' && row.owner_id === user.id
  const revisable = row.status === 'submitted' || row.workflow?.status === 'failed'
  const verification = row.workflow?.stages?.[2]?.result as Verification | null | undefined
  const best = verification?.quotes.find((candidate) => candidate.quote_id === verification.recommended_quote_id)
  const policyNotes = verification?.policy_notes ?? []
  const selectedNotes = policyNotes.filter((note) => !note.quote_id || note.quote_id === selectedQuote)
  const isReviewed = ['pending_approval', 'approved', 'ordered', 'rejected'].includes(row.status)
  const open = (name: DialogName) => { setError(''); setSuccess(''); setDialog(name) }
  const close = () => { if (!busy) { setDialog(null); setError('') } }
  const displaySource = (documentId: string, page: number) => setSource({ id: documentId, page })
  const run = async (call: () => Promise<unknown>, message: string, closeDialog = true) => {
    setBusy(true); setError(''); setSuccess('')
    try {
      await call(); resource.reload(); setSuccess(message)
      if (closeDialog) setDialog(null)
    } catch (cause) { setError((cause as Error).message) } finally { setBusy(false) }
  }
  return <>
    <Link className="back-link" to="/requests"><ArrowLeft size={16} /> Purchase requests</Link>
    <PageHeader title={row.title} eyebrow={<>{code('PR', row.number)} <span className="dot-divider" /> <Badge status={row.status} /></>}
      description={`${row.department} · ${titleCase(row.priority)} priority · Created ${dateLabel(row.created_at, true)}`}
      actions={<>
        {editing && <><Link className="button secondary" to={`${path}/edit`}>Edit draft</Link>
          <button className="button primary" disabled={busy} onClick={() => void run(() => send(`${path}/submit`), 'Request submitted for procurement review.')}>Submit request <ArrowRight size={16} /></button></>}
        {canBuy && row.status === 'submitted' && <button className="button primary" disabled={busy || !row.quotes?.length}
          onClick={() => void run(() => send(`${path}/run`), 'Analysis queued. You can follow the stages below.')}><Play size={16} /> Run analysis</button>}
        {canBuy && row.workflow?.status === 'failed' && <button className="button primary" disabled={busy}
          onClick={() => void run(() => send(`/workflows/${row.workflow?.id}/retry`), 'Failed stage queued for retry.')}><Play size={16} /> Resume workflow</button>}
        {canBuy && row.status === 'approved' && <>
          <button className="button secondary" disabled={busy} onClick={() => open('return_approved')}>Return to author</button>
          <button className="button primary" disabled={busy} onClick={() => {
          open('order')
          setProposal(null)
          void run(async () => { setProposal(await send<Proposal>(`${path}/order-proposal`)) }, '', false)
          }}><ClipboardCheck size={17} /> Prepare purchase order</button>
        </>}
      </>} />
    <ErrorNotice message={dialog ? undefined : error || resource.error} /><Success message={success} />
    {verification && isReviewed && <section className="recommendation">
      <div className="recommendation-icon"><Sparkles size={22} /></div>
      <div><p>SUPPLIER RECOMMENDATION</p><h2>{best ? best.supplier : 'No eligible supplier'}</h2>
        <span>{best ? `${currency(best.pricing?.total ?? 0, true)} landed total · ${best.delivery_days} day lead time · Score ${best.score}/100`
          : `${verification.verified_quote_count} verified quotes · ${verification.minimum_quotes} required. Review the comparison for each supplier’s eligibility.`}</span></div>
      {best && <div className="recommendation-value"><small>Estimated savings vs. budget</small><strong>{currency(verification.estimated_savings ?? 0, true)}</strong></div>}
    </section>}
    <div className="detail-grid">
      <div className="stack">
        <Panel title="Requested items" className="table-panel" action={<Badge status={row.priority} />}>
          <div className="table-wrap"><table><thead><tr><th>SKU</th><th>Item</th><th className="numeric">Quantity</th></tr></thead>
            <tbody>{row.items.map((item) => <tr key={item.sku}><td className="mono">{item.sku}</td><td className="strong">{item.name}</td><td className="numeric">{item.quantity}</td></tr>)}</tbody>
          </table></div>
          <div className="key-line"><span>Estimated budget <b>{currency(row.budget, true)}</b></span><span>Expected delivery <b>{dateLabel(row.delivery_date, true)}</b></span></div>
        </Panel>
        <Panel title="Supplier quotations" subtitle="Source documents and verified commercial terms"
          action={canBuy && revisable && <button className="button secondary" onClick={() => open('quote')}><Upload size={16} /> Upload quote</button>}>
          {row.quotes?.length ? <div className="record-list">{row.quotes.map((item) => <div className="record" key={item.id}>
            <div className="record-icon"><FileText size={18} /></div><div className="record-main"><strong>{item.supplier}</strong>
              <button className="text-link" onClick={() => displaySource(item.document_id, 1)}>{item.filename}</button>
              {item.alerts.map((alert) => <small className="warning-text" key={alert}><ShieldAlert size={14} />{alert}</small>)}
              {item.data && <small>Revision {item.revision} · {item.data.delivery_days} days · Net {item.data.payment_days}</small>}
            </div><div className="record-actions"><Badge status={item.status} />
              {canBuy && revisable && <button className="button secondary small" onClick={() => { setQuote(item); open('correct') }}>Correct</button>}</div>
          </div>)}</div> : <Empty label="No supplier quotations yet" detail="A buyer can upload quotes after submission." />}
        </Panel>
        {verification && isReviewed && <Panel title="Evidence comparison" subtitle="Landed cost includes line items, tax, and shipping." className="table-panel">
          <div className="table-wrap"><table><thead><tr><th>Supplier</th><th className="numeric">Landed cost</th><th>Lead time</th><th>Payment</th><th>Score</th><th>Policy</th></tr></thead>
            <tbody>{verification.quotes.map((item) => <tr key={item.quote_id}>
              <td><strong>{item.supplier}</strong>{item.quote_id === verification.recommended_quote_id && <small className="money-positive">Recommended</small>}</td>
              <td className="numeric strong">{item.pricing ? currency(item.pricing.total, true) : '—'}</td>
              <td>{item.delivery_days !== undefined ? `${item.delivery_days} d` : '—'}</td><td>{item.payment_days !== undefined ? `Net ${item.payment_days}` : '—'}</td>
              <td>{item.score ?? '—'}</td><td><Badge status={item.eligible ? 'eligible' : 'blocked'} /></td>
            </tr>)}</tbody>
          </table></div>
          <div className="evidence-details">{verification.quotes.map((item) => <details key={item.quote_id}><summary>{item.supplier} · scoring and terms</summary>
            {item.pricing && <p>Subtotal {currency(item.pricing.subtotal, true)} · Tax {currency(item.pricing.tax, true)} · Shipping {currency(item.pricing.shipping, true)}</p>}
            <div className="component-grid">{Object.entries(item.components).map(([key, value]) => <span key={key}>{titleCase(key)} <b>{value} / {verification.settings.weights[key as keyof typeof verification.settings.weights]}</b></span>)}</div>
            {item.checks.map((check) => <p className="warning-text" key={check}>{check}</p>)}
            {item.conditions?.map((condition) => <p key={condition}>{condition}</p>)}
          </details>)}</div>
        </Panel>}
        {verification && isReviewed && <Panel title="Policy evidence" subtitle="Relevant passages from the organization’s indexed sources">
          <div className="prose panel-padded">{verification.policy_evidence.answer}</div>
          <div className="panel-padded bottom"><CitationLinks citations={verification.policy_evidence.citations} onOpen={displaySource} /></div>
          {policyNotes.length > 0 && <div className="panel-padded bottom stack">
            <h3>Checks for the reviewer</h3>
            {policyNotes.map((note, index) => <div className="inset" key={index}>
              <strong>{note.reason === 'possible_conflict' ? 'Possible policy conflict' : 'Check for supporting evidence'}</strong>
              {note.quote_id && <small> · {verification.quotes.find((item) => item.quote_id === note.quote_id)?.supplier}</small>}
              <p>{note.citation.excerpt}</p>
              <CitationLinks citations={[note.citation]} onOpen={displaySource} />
            </div>)}
          </div>}
        </Panel>}
      </div>
      <div className="stack">
        {!!row.orders?.length && <Panel title="Purchase orders">
          <div className="record-list">{row.orders.map((order) => <div className="record" key={order.id}>
            <Link className="text-link" to={`/orders/${order.id}`}>{code('PO', order.number)}</Link>
            <Badge status={order.status} />
          </div>)}</div>
        </Panel>}
        <Panel title="Workflow" action={row.workflow && <LinkButton to={`/workflows/${row.workflow.id}`}>Execution</LinkButton>}>
          {row.workflow ? <WorkflowTimeline workflow={row.workflow} /> : <Empty label="Analysis has not started" />}
        </Panel>
        <Panel title="Supporting documents" action={(editing || canBuy && row.status === 'submitted') &&
          <button className="icon-button" aria-label="Attach supporting document" onClick={() => open('document')}><Plus size={18} /></button>}>
          {row.documents?.some((doc) => doc.kind !== 'quotation') ? <div className="record-list">
            {row.documents.filter((doc) => doc.kind !== 'quotation').map((doc) => <div className="record" key={doc.id}>
              <div className="record-icon"><FileText size={16} /></div><div className="record-main">
                <button className="text-link" onClick={() => displaySource(doc.id, 1)}>{doc.title}</button><small>{titleCase(doc.extraction_status)}</small>
              </div></div>)}</div> : <Empty label="No supporting documents" />}
        </Panel>
        <Panel title="Review history">
          {row.history?.length ? <div className="history">{row.history.map((entry) => <article key={entry.id}>
            <div><b>{entry.author_name}</b><small>{dateLabel(entry.created_at)}</small></div><Badge status={entry.action} /><p>{entry.comment}</p>
          </article>)}</div> : <Empty label="No review activity" />}
          {row.status === 'pending_approval' && reviewer(user.role) && <div className="panel-padded bottom">
            <button className="button primary full" onClick={() => {
              setAction(row.owner_id === user.id ? 'comment' : best ? 'approve' : 'request_changes')
              setSelectedQuote(best?.quote_id ?? '')
              open('decision')
            }}>
              <ClipboardCheck size={17} /> Record review decision</button>
          </div>}
        </Panel>
      </div>
    </div>
    {dialog === 'document' && <Modal title="Attach supporting document" onClose={close}><ErrorNotice message={error} />
      <form className="stack" onSubmit={submit((form) => run(() => send(`${path}/documents`, form), 'Supporting document attached.'))}>
        <Field label="Document type"><select name="kind"><option value="supporting">Supporting document</option><option value="contract">Contract</option></select></Field>
        <Field label="PDF, TXT or Markdown"><input name="file" type="file" accept={accept} required /></Field>
        <FormActions onCancel={close} label="Attach document" busy={busy} />
      </form>
    </Modal>}
    {dialog === 'quote' && <Modal title="Upload supplier quotation" onClose={close}><ErrorNotice message={error || suppliers.error} />
      <form className="stack" onSubmit={submit((form) => run(() => send(`${path}/quotes`, form), 'Quotation uploaded. Run analysis to extract its terms.'))}>
        <Field label="Supplier"><select name="supplier_id" required defaultValue=""><option value="" disabled>Select supplier</option>
          {suppliers.data?.map((supplier) => <option value={supplier.id} key={supplier.id}>{supplier.name}</option>)}</select></Field>
        <Field label="Quotation document"><input name="file" type="file" accept={accept} required /></Field>
        <Hint>Upload one PDF, TXT or Markdown quote per supplier. A replacement creates a new revision.</Hint>
        <FormActions onCancel={close} label="Upload quotation" busy={busy} />
      </form>
    </Modal>}
    {dialog === 'correct' && quote && <CorrectionForm request={row} quote={quote} onClose={close} busy={busy} error={error}
      onSave={(data, comment) => run(() => send(`${path}/quotes/${quote.id}`, { data, comment }, 'PATCH'), 'Correction recorded. Re-run analysis before approval.')} />}
    {dialog === 'decision' && <Modal title="Record review decision" onClose={close}><ErrorNotice message={error} />
      <form className="stack" onSubmit={submit((form) => run(() => send(`${path}/review`, {
        action, comment: form.get('comment'), quote_id: action === 'approve' ? form.get('quote_id') : null,
        policy_checked: form.get('policy_checked') === 'on',
      }), 'Review decision recorded.'))}>
        <Field label="Decision"><select value={action} onChange={(event) => setAction(event.target.value)}>
          {row.owner_id !== user.id && <>
            <option value="approve" disabled={!best}>Approve selected quote</option>
            <option value="request_changes">Request quote changes</option>
            <option value="return_to_draft">Return request to author</option>
            <option value="reject">Reject request</option>
          </>}<option value="comment">Comment only</option>
        </select></Field>
        {action === 'approve' && <Field label="Quotation to approve"><select name="quote_id" value={selectedQuote}
          onChange={(event) => setSelectedQuote(event.target.value)} required>
          {verification?.quotes.filter((item) => item.eligible).map((item) => <option key={item.quote_id} value={item.quote_id}>
            {item.supplier} · {currency(item.pricing?.total ?? 0, true)}</option>)}
        </select></Field>}
        {action === 'approve' && selectedNotes.length > 0 && <div className="stack" key={selectedQuote}>
          <div className="inset"><strong>Policy notes for this quote</strong>
            {selectedNotes.map((note, index) => <p key={index}>{note.citation.excerpt} · {note.citation.title}</p>)}
          </div>
          <Field label="I verified that the cited requirements are satisfied"><input name="policy_checked" type="checkbox" required /></Field>
        </div>}
        <Field label="Reviewer comment"><textarea name="comment" rows={4} required maxLength={2000} /></Field>
        <FormActions busy={busy} onCancel={close} label={action === 'approve' ? 'Approve quote' : 'Save decision'} />
      </form>
    </Modal>}
    {dialog === 'order' && <Modal title="Confirm purchase order" onClose={close}><ErrorNotice message={error} />
      {busy && !proposal && <Pending />}
      {proposal && <form className="stack" onSubmit={submit(() => run(async () => {
        const order = await send<Order>(`/order-proposals/${proposal.id}/confirm`)
        navigate(`/orders/${order.id}`)
      }, 'Purchase order issued.'))}>
        <div className="inset"><small>Approved supplier</small><h3>{proposal.approved.supplier}</h3><strong>{currency(proposal.approved.pricing.total, true)} total</strong></div>
        <Hint>This confirmation issues the order against the quote revision already approved by the reviewer.</Hint>
        <FormActions onCancel={close} label="Issue purchase order" busy={busy} />
      </form>}
    </Modal>}
    {dialog === 'return_approved' && <Modal title="Return approved request to author" onClose={close}>
      <ErrorNotice message={error} />
      <form className="stack" onSubmit={submit((form) => run(() => send(`${path}/return-approved`, {
        comment: form.get('comment'),
      }), 'Request returned to its author for edits and a new approval.'))}>
        <Hint>The earlier approval stays in the history. The author must resubmit before a new order can be issued.</Hint>
        <Field label="Reason for returning"><textarea name="comment" rows={4} required maxLength={2000} /></Field>
        <FormActions label="Return request" onCancel={close} busy={busy} />
      </form>
    </Modal>}
    {source && <DocumentViewer id={source.id} initialPage={source.page} onClose={() => setSource(null)} />}
  </>
}

function CorrectionForm({ request, quote, busy, error, onClose, onSave }: {
  request: RequestRow; quote: Quote; busy: boolean; error: string; onClose: () => void; onSave: (data: QuoteData, comment: string) => Promise<void>
}) {
  const old = quote.data
  const [lines, setLines] = useState<QuoteLine[]>(old?.items ?? request.items.map((item) => ({ ...item, unit_price: '' })))
  return <Modal title={`Correct ${quote.supplier} quotation`} onClose={onClose} wide>
    <ErrorNotice message={error} />
    <form className="stack" onSubmit={submit((form) => onSave({
      currency: 'USD', items: lines, shipping: String(form.get('shipping')), tax_pct: String(form.get('tax')),
      payment_days: Number(form.get('payment')), delivery_days: Number(form.get('delivery')),
      conditions: String(form.get('conditions')).split('\n').map((line) => line.trim()).filter(Boolean),
    }, String(form.get('comment'))))}>
      <Hint>Compare every change with the original quotation. The correction creates a new auditable revision.</Hint>
      <div className="stack">{lines.map((line, index) => <div className="item-row quote-line" key={index}>
        {(['sku', 'name', 'quantity', 'unit_price'] as const).map((key) => <Field key={key} label={{ sku: 'SKU', name: 'Item', quantity: 'Quantity', unit_price: 'Unit price (USD)' }[key]}>
          <input required type={key === 'quantity' || key === 'unit_price' ? 'number' : 'text'} min={key === 'quantity' ? 1 : 0}
            step={key === 'unit_price' ? '0.01' : '1'} value={line[key]} onChange={(event) => {
              const value = key === 'quantity' ? Number(event.target.value) : event.target.value
              setLines(lines.map((item, idx) => idx === index ? { ...item, [key]: value } : item))
            }} /></Field>)}
        <button type="button" className="icon-button" aria-label={`Remove quote line ${index + 1}`} disabled={lines.length <= 1}
          onClick={() => setLines(lines.filter((_, idx) => idx !== index))}><Trash2 size={16} /></button>
      </div>)}</div>
      <button type="button" className="button secondary fit" disabled={lines.length >= 30} onClick={() => setLines([...lines, { ...blankItem, unit_price: '' }])}><Plus size={16} /> Add quote line</button>
      <div className="fields compact-fields">
        <Field label="Tax rate (%)"><input type="number" name="tax" required min={0} max={100} step="0.01" defaultValue={old?.tax_pct} /></Field>
        <Field label="Shipping (USD)"><input type="number" name="shipping" required min={0} step="0.01" defaultValue={old?.shipping} /></Field>
        <Field label="Delivery (days)"><input type="number" name="delivery" required min={0} max={365} defaultValue={old?.delivery_days} /></Field>
        <Field label="Payment (net days)"><input type="number" name="payment" required min={0} max={365} defaultValue={old?.payment_days} /></Field>
        <Field label="Contract conditions, one per line" className="span-2"><textarea name="conditions" rows={3} defaultValue={old?.conditions.join('\n')} /></Field>
        <Field label="Reason for correction" className="span-2"><textarea name="comment" rows={3} required maxLength={2000} /></Field>
      </div>
      <FormActions label="Save corrected quotation" busy={busy} onCancel={onClose} />
    </form>
  </Modal>
}
