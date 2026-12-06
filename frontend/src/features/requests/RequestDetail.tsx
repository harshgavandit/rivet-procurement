import { useState } from 'react'
import { ArrowLeft, ArrowRight, ClipboardCheck, FileText, Play, Plus, ShieldAlert, Sparkles, Trash2, Upload } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Order, Quote, QuoteData, QuoteLine, RequestRow, Snapshot, Supplier, User, Verification } from '../../shared/types'
import {
  Badge, Empty, ErrorNotice, Field, FormActions, Hint, LinkButton, Modal, PageHeader, Panel, Pending, submit, Success,
} from '../../shared/components/ui'
import { buyer, reviewer } from '../auth/access'
import { CitationLinks, DocumentViewer } from '../../shared/components/DocumentEvidence'
import { code, currency, dateLabel, titleCase } from '../../shared/format'
import { WorkflowTimeline } from '../workflows/WorkflowTimeline'
import { blankItem } from './items'

const accept = '.pdf,.txt,.md'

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
