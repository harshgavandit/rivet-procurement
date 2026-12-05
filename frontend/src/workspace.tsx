import { useState } from 'react'
import { ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, Building2, FileText, GitBranch, Plus, Search, Sparkles, Upload } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { send, useResource } from './api'
import { WorkflowTimeline } from './requests'
import type { Answer, Citation, DocumentRecord, Member, Order, Organization, Role, Settings, Supplier, TraceRow, User, Workflow } from './types'
import {
  Badge, buyer, CitationLinks, code, currency, dateLabel, DocumentViewer, duration, Empty, ErrorNotice, Field, FormActions,
  Hint, initials, Modal, number, PageHeader, Panel, Pending, roleLabels, submit, Success, titleCase, usdCost,
} from './ui'

function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const run = async (action: () => Promise<void>, message = '') => {
    setBusy(true); setError(''); setSuccess('')
    try { await action(); setSuccess(message) } catch (cause) { setError((cause as Error).message) } finally { setBusy(false) }
  }
  return { busy, error, success, run, reset: () => { setError(''); setSuccess('') } }
}

const categories = ['Raw materials', 'Machining', 'Fluid systems', 'Tooling', 'Electrical', 'Safety', 'Services']

export function Suppliers({ user }: { user: User }) {
  const canBuy = buyer(user.role)
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [active, setActive] = useState('')
  const [checked, setChecked] = useState<string[]>([])
  const [comparison, setComparison] = useState<Supplier[] | null>(null)
  const [edit, setEdit] = useState<Supplier | 'new' | null>(null)
  const [detailId, setDetailId] = useState<string | null>(null)
  const [page, setPage] = useState(0)
  const result = useResource<Supplier[]>(`/suppliers?q=${encodeURIComponent(query)}&category=${encodeURIComponent(category)}${active ? `&active=${active}` : ''}&limit=12&offset=${page * 12}`)
  const directoryCategories = useResource<string[]>('/suppliers/categories')
  const detail = useResource<Supplier>(detailId ? `/suppliers/${detailId}` : null)
  const action = useAction()
  const choose = (id: string) => setChecked(checked.includes(id) ? checked.filter((value) => value !== id) : [...checked, id])
  return <>
    <PageHeader title="Suppliers" description="Find suppliers, review performance, and compare commercial profiles."
      actions={canBuy && <button className="button primary" onClick={() => { action.reset(); setEdit('new') }}><Plus size={18} /> Add supplier</button>} />
    <ErrorNotice message={result.error || (!edit ? action.error : '')} /><Success message={action.success} />
    <Panel className="table-panel">
      <div className="toolbar">
        <form className="search-control" onSubmit={(event) => { event.preventDefault(); setQuery(search.trim()); setPage(0) }}>
          <Search size={17} /><input aria-label="Search suppliers" placeholder="Search name, category, or product" value={search}
            onChange={(event) => { setSearch(event.target.value); if (!event.target.value) { setQuery(''); setPage(0) } }} />
          <button type="submit">Search</button>
        </form>
        <select aria-label="Supplier category" value={category} onChange={(event) => { setCategory(event.target.value); setPage(0) }}>
          <option value="">All categories</option>{directoryCategories.data?.map((value) => <option key={value}>{value}</option>)}
        </select>
        <select aria-label="Supplier activity" value={active} onChange={(event) => { setActive(event.target.value); setPage(0) }}>
          <option value="">All suppliers</option><option value="true">Active</option><option value="false">Inactive</option>
        </select>
        <button className="button secondary push" disabled={checked.length < 2 || action.busy} onClick={() => void action.run(async () => {
          setComparison(await send<Supplier[]>('/suppliers/compare', { ids: checked }))
        })}>Compare{checked.length ? ` (${checked.length})` : ''}</button>
      </div>
      {result.data?.length ? <div className="table-wrap"><table>
        <thead><tr><th>Compare</th><th>Supplier</th><th>Category</th><th>On-time delivery</th><th>Rating</th><th>Payment</th><th>Status</th><th aria-label="Open supplier" /></tr></thead>
        <tbody>{result.data.map((row) => <tr key={row.id}>
          <td><input type="checkbox" aria-label={`Compare ${row.name}`} checked={checked.includes(row.id)}
            disabled={checked.length >= 8 && !checked.includes(row.id)} onChange={() => choose(row.id)} /></td>
          <td><button className="table-primary plain-button" onClick={() => setDetailId(row.id)}>{row.name}</button><small>{row.contact}</small></td>
          <td>{row.category}</td><td>{number(row.on_time_pct)}%</td><td>{number(row.rating)} / 5</td><td>Net {row.payment_days}</td>
          <td><Badge status={row.active ? 'active' : 'inactive'} /></td>
          <td><button className="row-arrow" aria-label={`Open ${row.name}`} onClick={() => setDetailId(row.id)}><ArrowUpRight size={16} /></button></td>
        </tr>)}</tbody>
      </table></div> : result.data ? <Empty label="No matching suppliers" /> : !result.error && <Pending />}
      <div className="pagination"><span>Page {page + 1}</span><button className="button secondary" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
        <button className="button secondary" disabled={(result.data?.length ?? 0) < 12} onClick={() => setPage(page + 1)}>Next</button></div>
    </Panel>
    {detailId && !edit && <Modal title={detail.data?.name || 'Supplier profile'} onClose={() => setDetailId(null)} wide>
      <ErrorNotice message={detail.error} />
      {!detail.data && !detail.error && <Pending />}
      {detail.data && <div className="stack">
        <div className="profile-card"><div className="record-icon"><Building2 size={22} /></div><div><strong>{detail.data.category}</strong>
          <p>{detail.data.contact} · {detail.data.email}</p></div><Badge status={detail.data.active ? 'active' : 'inactive'} /></div>
        <div className="component-grid"><span>On time <b>{detail.data.on_time_pct}%</b></span><span>Rating <b>{detail.data.rating}/5</b></span><span>Payment <b>Net {detail.data.payment_days}</b></span></div>
        <div><h3>Products</h3><div className="tags">{detail.data.products.map((product) => <span key={product}>{product}</span>)}</div></div>
        <div><h3>Quotation history</h3>{!detail.data.historical_quotes?.length ? <Empty label="No historical quotations" /> :
          <div className="record-list">{detail.data.historical_quotes.map((row) => <div className="record" key={row.id}>
            <div className="record-main"><Link className="text-link" to={`/requests/${row.request_id}`}>{row.title}</Link><small>{code('PR', row.number)} · {dateLabel(row.created_at)}</small></div>
            <Badge status={row.status} /></div>)}</div>}</div>
        {canBuy && <button className="button primary fit" onClick={() => { action.reset(); setEdit(detail.data || null) }}>Edit supplier profile</button>}
      </div>}
    </Modal>}
    {edit && <Modal title={edit === 'new' ? 'Add supplier' : 'Edit supplier profile'} onClose={() => { if (!action.busy) setEdit(null) }} wide>
      <ErrorNotice message={action.error} />
      <SupplierForm row={edit === 'new' ? undefined : edit} busy={action.busy} onClose={() => setEdit(null)}
        onSave={(form) => action.run(async () => {
          await send(edit === 'new' ? '/suppliers' : `/suppliers/${edit.id}`, supplierPayload(form), edit === 'new' ? 'POST' : 'PATCH')
          setEdit(null); result.reload(); detail.reload(); directoryCategories.reload()
        }, 'Supplier profile saved.')} />
    </Modal>}
    {comparison && <Modal title="Supplier comparison" onClose={() => setComparison(null)} wide>
      <div className="table-wrap"><table><thead><tr><th>Supplier</th><th>On time</th><th>Rating</th><th>Payment</th><th>Quotes</th></tr></thead>
        <tbody>{comparison.map((row) => <tr key={row.id}><td className="strong">{row.name}</td><td>{row.on_time_pct}%</td>
          <td>{row.rating}/5</td><td>Net {row.payment_days}</td><td>{row.quote_count}</td></tr>)}</tbody>
      </table></div>
    </Modal>}
  </>
}

function supplierPayload(form: FormData) {
  return {
    name: form.get('name'), category: form.get('category'), email: form.get('email'), contact: form.get('contact'),
    products: String(form.get('products')).split('\n').map((item) => item.trim()).filter(Boolean),
    on_time_pct: form.get('on_time_pct'), rating: form.get('rating'), payment_days: Number(form.get('payment_days')),
    active: form.get('active') === 'on',
  }
}

function SupplierForm({ row, busy, onSave, onClose }: { row?: Supplier; busy: boolean; onSave: (form: FormData) => Promise<void>; onClose: () => void }) {
  return <form className="stack" onSubmit={submit(onSave)}><div className="fields compact-fields">
    <Field label="Name"><input name="name" required maxLength={160} defaultValue={row?.name} /></Field>
    <Field label="Category"><input name="category" list="supplier-categories" required defaultValue={row?.category} /><datalist id="supplier-categories">
      {categories.map((category) => <option key={category} value={category} />)}</datalist></Field>
    <Field label="Contact name"><input name="contact" required defaultValue={row?.contact} /></Field>
    <Field label="Contact email"><input name="email" type="email" required defaultValue={row?.email} /></Field>
    <Field label="On-time delivery (%)"><input name="on_time_pct" type="number" min={0} max={100} step="0.01" required defaultValue={row?.on_time_pct ?? 95} /></Field>
    <Field label="Rating (out of 5)"><input name="rating" type="number" min={0} max={5} step="0.01" required defaultValue={row?.rating ?? 4} /></Field>
    <Field label="Net payment days"><input name="payment_days" type="number" min={0} max={365} required defaultValue={row?.payment_days ?? 30} /></Field>
    <Field label="Active supplier"><input name="active" type="checkbox" defaultChecked={row?.active ?? true} /></Field>
    <Field className="span-2" label="Products, one per line"><textarea name="products" rows={3} required defaultValue={row?.products.join('\n')} /></Field>
  </div><FormActions label="Save supplier" onCancel={onClose} busy={busy} /></form>
}

export function Knowledge({ user }: { user: User }) {
  const documents = useResource<DocumentRecord[]>('/knowledge')
  const action = useAction()
  const [upload, setUpload] = useState(false)
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [question, setQuestion] = useState('')
  const [source, setSource] = useState<{ id: string; page: number } | null>(null)
  const openSource = (id: string, page = 1) => setSource({ id, page })
  return <>
    <PageHeader title="Knowledge base" description="Search your organization’s procurement policies, guidelines, and historical agreements."
      actions={buyer(user.role) && <button className="button primary" onClick={() => { action.reset(); setUpload(true) }}><Upload size={17} /> Upload document</button>} />
    {!upload && <ErrorNotice message={action.error} />}<Success message={action.success} />
    <section className="knowledge-ask">
      <div className="knowledge-heading"><div className="ai-mark"><Sparkles size={20} /></div><div><h2>Ask a policy question</h2><p>Answers include excerpts you can verify against the source.</p></div></div>
      <form className="ask-form" onSubmit={submit(() => action.run(async () => {
        setAnswer(null)
        setAnswer(await send<Answer>('/knowledge/ask', { question }))
      }))}>
        <input aria-label="Policy question" placeholder="What are our minimum payment terms?" value={question}
          onChange={(event) => setQuestion(event.target.value)} minLength={3} maxLength={700} required />
        <button className="button primary" disabled={action.busy}>{action.busy && !upload ? 'Searching…' : 'Ask policies'}<ArrowRight size={17} /></button>
      </form>
      {answer && <div className="knowledge-answer"><div className="prose">{answer.answer}</div>
        <CitationLinks citations={answer.citations} onOpen={openSource} /></div>}
    </section>
    <Panel title="Indexed documents" subtitle="Documents available to tenant-scoped retrieval" className="table-panel">
      <ErrorNotice message={documents.error} />
      {documents.data?.length ? <div className="table-wrap"><table><thead><tr><th>Document</th><th>Type</th><th>Chunks</th><th>Indexed</th><th aria-label="Open document" /></tr></thead>
        <tbody>{documents.data.map((doc) => <tr key={doc.id}>
          <td><div className="table-with-icon"><span className="record-icon"><BookOpen size={17} /></span><div>
            <button className="table-primary plain-button" onClick={() => openSource(doc.id)}>{doc.title}</button><small>{doc.filename}</small></div></div></td>
          <td><Badge status={doc.kind} /></td><td>{doc.chunks}</td><td>{dateLabel(doc.created_at, true)}</td>
          <td><button className="row-arrow" aria-label={`Open ${doc.title}`} onClick={() => openSource(doc.id)}><ArrowUpRight size={16} /></button></td>
        </tr>)}</tbody>
      </table></div> : documents.data ? <Empty label="No indexed documents" /> : !documents.error && <Pending />}
    </Panel>
    {upload && <Modal title="Index a knowledge document" onClose={() => { if (!action.busy) setUpload(false) }}>
      <ErrorNotice message={action.error} />
      <form className="stack" onSubmit={submit((form) => action.run(async () => {
        await send('/knowledge', form); documents.reload(); setUpload(false)
      }, 'Document indexed and available to retrieval.'))}>
        <Field label="Document title"><input name="title" maxLength={160} required /></Field>
        <Field label="Document type"><select name="kind"><option value="policy">Policy</option><option value="guideline">Internal guideline</option>
          <option value="historical_contract">Historical contract</option></select></Field>
        <Field label="Document file"><input type="file" name="file" accept=".pdf,.txt,.md" required /></Field>
        <FormActions label="Index document" busy={action.busy} onCancel={() => setUpload(false)} />
      </form>
    </Modal>}
    {source && <DocumentViewer id={source.id} initialPage={source.page} onClose={() => setSource(null)} />}
  </>
}

export function Orders() {
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(0)
  const result = useResource<Order[]>(`/orders?status=${status}&limit=15&offset=${page * 15}`)
  return <>
    <PageHeader title="Purchase orders" description="Review issued orders and the approved quotations behind them." />
    <Panel className="table-panel"><div className="toolbar"><select aria-label="Order status" value={status} onChange={(event) => { setStatus(event.target.value); setPage(0) }}>
      <option value="">All statuses</option>{['issued', 'acknowledged', 'received', 'cancelled'].map((item) => <option key={item} value={item}>{titleCase(item)}</option>)}
    </select></div>
      <ErrorNotice message={result.error} />
      {result.data?.length ? <div className="table-wrap"><table><thead><tr><th>Purchase order</th><th>Supplier</th><th>Status</th><th>Date</th><th className="numeric">Total</th><th aria-label="Open order" /></tr></thead>
        <tbody>{result.data.map((row) => <tr key={row.id}>
          <td><Link to={`/orders/${row.id}`} className="table-primary">{row.title}</Link><small>{code('PO', row.number)}</small></td>
          <td>{row.supplier}</td><td><Badge status={row.status} /></td><td>{dateLabel(row.created_at)}</td><td className="numeric strong">{currency(row.total, true)}</td>
          <td><Link to={`/orders/${row.id}`} className="row-arrow" aria-label={`Open order ${code('PO', row.number)}`}><ArrowUpRight size={16} /></Link></td>
        </tr>)}</tbody></table></div> : result.data ? <Empty label="No matching purchase orders" /> : !result.error && <Pending />}
      <div className="pagination"><span>Page {page + 1}</span><button className="button secondary" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
        <button className="button secondary" disabled={(result.data?.length ?? 0) < 15} onClick={() => setPage(page + 1)}>Next</button></div>
    </Panel>
  </>
}

export function OrderDetail({ user }: { user: User }) {
  const { id } = useParams()
  const result = useResource<Order>(`/orders/${id}`)
  const row = result.data
  const snap = row?.snapshot
  const [source, setSource] = useState<{ id: string; page: number } | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const action = useAction()
  if (!row || !snap) return result.error ? <ErrorNotice message={result.error} /> : <Pending />
  const transitions = row.status === 'issued' ? ['acknowledged', 'cancelled'] : row.status === 'acknowledged' ? ['received', 'cancelled'] : []
  return <>
    <Link to="/orders" className="back-link"><ArrowLeft size={16} /> Purchase orders</Link>
    <PageHeader title={snap.request.title} eyebrow={<>{code('PO', row.number)} <span className="dot-divider" /> <Badge status={row.status} /></>}
      description={`${snap.supplier} · Issued ${dateLabel(row.created_at, true)}`} />
    <ErrorNotice message={result.error || (!status ? action.error : '')} /><Success message={action.success} />
    <div className="detail-grid"><div className="stack">
      <Panel title="Approved quotation" subtitle={`${snap.supplier} · Revision ${snap.quote_revision}`} className="table-panel"
        action={<button className="button secondary" onClick={() => setSource({ id: snap.document_id, page: 1 })}><FileText size={16} /> Source quote</button>}>
        <div className="table-wrap"><table><thead><tr><th>SKU</th><th>Item</th><th className="numeric">Quantity</th><th className="numeric">Unit price</th></tr></thead>
          <tbody>{snap.quote.items.map((item) => <tr key={item.sku}><td className="mono">{item.sku}</td><td>{item.name}</td>
            <td className="numeric">{item.quantity}</td><td className="numeric">{currency(item.unit_price, true)}</td></tr>)}</tbody>
        </table></div>
        <div className="key-line"><span>Payment <b>Net {snap.quote.payment_days}</b></span><span>Lead time <b>{snap.quote.delivery_days} days</b></span></div>
        {!!snap.quote.conditions.length && <div className="panel-padded bottom prose">{snap.quote.conditions.join('\n')}</div>}
      </Panel>
      <Panel title="Approval history"><div className="history">{snap.approval_history?.map((entry, index) => <article key={index}>
        <div><b>{entry.author_name}</b><small>{dateLabel(entry.created_at)}</small></div><Badge status={entry.action} /><p>{entry.comment}</p>
      </article>)}</div></Panel>
      <Panel title="Applicable policy references"><div className="panel-padded bottom"><CitationLinks citations={snap.policy_references}
        onOpen={(id, page) => setSource({ id, page })} />{!snap.policy_references.length && <p>No passages were linked at approval.</p>}</div></Panel>
      {!!snap.policy_notes?.length && <Panel title="Policy notes checked at approval"><div className="panel-padded bottom stack">
        {snap.policy_notes.map(({ citation }, index) => <div className="inset" key={index}>
          <p>{citation.excerpt}</p><CitationLinks citations={[citation]} onOpen={(id, page) => setSource({ id, page })} />
        </div>)}
      </div></Panel>}
    </div><div className="stack">
      <Panel title="Order totals"><div className="cost-lines">
        {(['subtotal', 'tax', 'shipping', 'total'] as const).map((key) => <div key={key}><span>{titleCase(key)}</span><b>{currency(snap.pricing[key], true)}</b></div>)}
      </div></Panel>
      <Panel title="Fulfillment"><div className="panel-padded bottom stack">
        <div><small>Expected delivery</small><h3>{dateLabel(snap.request.delivery_date, true)}</h3></div>
        <Link className="text-link" to={`/requests/${snap.request.id}`}>Open {code('PR', snap.request.number)} <ArrowUpRight size={14} /></Link>
        {buyer(user.role) && transitions.length > 0 && <div className="button-group">{transitions.map((item) =>
          <button className={`button ${item === 'cancelled' ? 'secondary' : 'primary'}`} type="button" key={item}
            onClick={() => { action.reset(); setStatus(item) }}>{item === 'cancelled' ? 'Cancel order' : `Mark ${item}`}</button>)}</div>}
      </div></Panel>
    </div></div>
    {source && <DocumentViewer id={source.id} initialPage={source.page} onClose={() => setSource(null)} />}
    {status && <Modal title="Update order status" onClose={() => { if (!action.busy) setStatus(null) }}>
      <ErrorNotice message={action.error} /><form onSubmit={submit(() => action.run(async () => {
        await send(`/orders/${id}`, { status }, 'PATCH'); result.reload(); setStatus(null)
      }, 'Order status updated.'))}><p>{status === 'cancelled'
        ? `Cancel ${code('PO', row.number)} and return the request to draft? A replacement needs a fresh analysis and approval.`
        : `Change ${code('PO', row.number)} to ${status}?`}</p>
        <FormActions label="Confirm status" busy={action.busy} onCancel={() => setStatus(null)} /></form>
    </Modal>}
  </>
}

export function Workflows() {
  const { id } = useParams()
  const result = useResource<Workflow[]>(id ? null : '/workflows', 3500)
  const execution = useResource<Workflow>(id ? `/workflows/${id}` : null, 2500)
  if (id) return <>
    <Link className="back-link" to="/workflows"><ArrowLeft size={16} /> Workflows</Link>
    <PageHeader title="Workflow execution" description={`Execution ${id}`}
      actions={execution.data && <Link className="button secondary" to={`/requests/${execution.data.request_id}`}>Open request <ArrowUpRight size={16} /></Link>} />
    <ErrorNotice message={execution.error} />
    {execution.data ? <div className="detail-grid"><Panel title="Stage timeline" action={<Badge status={execution.data.status} />}><WorkflowTimeline workflow={execution.data} /></Panel>
      <Panel title="Stage outputs"><div className="evidence-details">{execution.data.stages?.map((stage) =>
        <details key={stage.position}><summary>{titleCase(stage.name)}</summary>
          <p>Attempts {stage.attempts} · {titleCase(stage.status)}</p>
          {stage.started_at && <p>Started {new Date(stage.started_at).toLocaleString()}</p>}
          {stage.finished_at && <p>Finished {new Date(stage.finished_at).toLocaleString()}</p>}
          {stage.error && <p className="warning-text">{titleCase(stage.error)}</p>}
          {stage.attempt_history?.map((attempt) => <p key={attempt.attempt}>Attempt {attempt.attempt} · {titleCase(attempt.status)}
            {attempt.error && ` · ${titleCase(attempt.error)}`} · {new Date(attempt.started_at).toLocaleString()}</p>)}
          {stage.result && <pre className="source-text">{JSON.stringify(stage.result, null, 2)}</pre>}
        </details>)}</div></Panel></div> : !execution.error && <Pending />}
  </>
  return <>
    <PageHeader title="Workflows" description="Track asynchronous analysis, human review, and recoverable failures." />
    <Panel className="table-panel">
      <ErrorNotice message={result.error} />
      {result.data?.length ? <div className="table-wrap"><table><thead><tr><th>Request</th><th>Current stage</th><th>Status</th><th>Attempts</th><th>Started</th><th aria-label="Open execution" /></tr></thead>
        <tbody>{result.data.map((row) => <tr key={row.id}><td><div className="table-with-icon"><span className="record-icon"><GitBranch size={17} /></span><div>
          <Link to={`/workflows/${row.id}`} className="table-primary">{row.title}</Link><small>{code('PR', row.number)}</small></div></div></td>
          <td>{titleCase(row.stage_name)}{row.error && <small className="warning-text">{titleCase(row.error)}</small>}</td>
          <td><Badge status={row.status} /></td><td>{row.attempts}</td><td>{dateLabel(row.created_at)}</td>
          <td><Link to={`/workflows/${row.id}`} className="row-arrow" aria-label={`Open execution for ${row.title}`}><ArrowUpRight size={16} /></Link></td>
        </tr>)}</tbody>
      </table></div> : result.data ? <Empty label="No workflow executions yet" /> : !result.error && <Pending />}
    </Panel>
  </>
}

type ToolResponse = { tool: string; result: { citations?: Citation[]; approved?: Order['snapshot']; name?: string; category?: string; rating?: number; on_time_pct?: number } }

export function Operations() {
  const result = useResource<{ mode: string; model: string; calls: TraceRow[] }>('/ai/traces', 3500)
  const action = useAction()
  const [tool, setTool] = useState<ToolResponse | null>(null)
  const [source, setSource] = useState<{ id: string; page: number } | null>(null)
  return <>
    <PageHeader title="AI operations" description="Inspect model activity, usage, latency, and failures." eyebrow={result.data && <Badge status={result.data.mode} />} />
    <Panel title="Procurement assistant" subtitle="Use a supplier or approved request UUID for a specific lookup.">
      <div className="panel-padded bottom stack"><ErrorNotice message={action.error} />
        <form className="ask-form" onSubmit={submit((form) => action.run(async () => {
          setTool(null); setTool(await send<ToolResponse>('/ai/assistant', { question: form.get('question') })); result.reload()
        }))}>
          <input name="question" aria-label="Assistant question" placeholder="Find the policy for competitive quotations" minLength={3} maxLength={700} required />
          <button className="button primary" disabled={action.busy}><Sparkles size={16} />{action.busy ? 'Running…' : 'Run assistant'}</button>
        </form>
        {tool && <div className="inset"><strong>{titleCase(tool.tool)}</strong>
          {tool.result.citations?.map((evidence) => <p className="prose" key={evidence.ref}>{evidence.excerpt}</p>)}
          {tool.result.citations && <CitationLinks citations={tool.result.citations} onOpen={(id, page) => setSource({ id, page })} />}
          {tool.result.citations?.length === 0 && <p>No relevant documents were found.</p>}
          {tool.result.name && <p>{tool.result.name} · {tool.result.category} · {tool.result.on_time_pct}% on time</p>}
          {tool.result.approved && <p>{tool.result.approved.supplier} · {currency(tool.result.approved.pricing.total, true)} · Awaiting explicit buyer confirmation</p>}
        </div>}
      </div>
    </Panel>
    <Panel title="Model execution log" subtitle={result.data?.model} className="table-panel">
      <ErrorNotice message={result.error} />
      {result.data?.calls.length ? <div className="table-wrap"><table><thead><tr><th>Operation</th><th>Status</th><th>Model</th><th>Tokens in / out</th><th>Est. cost</th><th>Latency</th><th>Date</th></tr></thead>
        <tbody>{result.data.calls.map((row) => <tr key={row.id}><td className="strong">{titleCase(row.operation)}
          {row.workflow_id && <small><Link className="text-link" to={`/workflows/${row.workflow_id}`}>Execution <ArrowUpRight size={12} /></Link></small>}</td>
          <td><Badge status={row.error_code ? 'failed' : 'succeeded'} />{row.error_code && <small>{titleCase(row.error_code)}</small>}</td>
          <td>{row.model}</td><td>{number(row.input_tokens)} / {number(row.output_tokens)}</td>
          <td>{row.estimated_usd === null ? '—' : usdCost(row.estimated_usd)}</td><td>{duration(row.latency_ms)}</td><td>{dateLabel(row.created_at)}</td>
        </tr>)}</tbody></table></div> : result.data ? <Empty label="No AI calls yet" /> : !result.error && <Pending />}
    </Panel>
    {source && <DocumentViewer id={source.id} initialPage={source.page} onClose={() => setSource(null)} />}
  </>
}

const tenantRoles = ['org_admin', 'manager', 'employee', 'approver'] as const

export function OrganizationAdmin({ user }: { user: User }) {
  const settings = useResource<Settings>('/settings')
  const members = useResource<Member[]>('/members')
  const [editing, setEditing] = useState<Member | 'new' | null>(null)
  const action = useAction()
  return <>
    <PageHeader title="Organization settings" description="Manage tenant membership and the procurement controls used in future workflow runs." />
    <ErrorNotice message={settings.error || members.error || (!editing ? action.error : '')} /><Success message={action.success} />
    {settings.data ? <Panel title="Procurement controls" subtitle="Workflows store the rules that were active when they started.">
      <SettingsForm settings={settings.data} busy={action.busy} onSave={(body) => action.run(async () => {
        await send('/settings', body, 'PUT'); settings.reload()
      }, 'Procurement controls saved.')} />
    </Panel> : !settings.error && <Pending />}
    <Panel title="Organization members" className="table-panel" action={<button className="button secondary"
      onClick={() => { action.reset(); setEditing('new') }}><Plus size={16} /> Add member</button>}>
      {members.data ? <div className="table-wrap"><table><thead><tr><th>Member</th><th>Role</th><th>Status</th><th aria-label="Member actions" /></tr></thead>
        <tbody>{members.data.map((member) => <tr key={member.id}><td><div className="table-with-icon"><span className="top-avatar">{initials(member.name)}</span>
          <div><strong>{member.name}</strong><small>{member.email}</small></div></div></td>
          <td>{roleLabels[member.role]}</td><td><Badge status={member.active ? 'active' : 'inactive'} /></td>
          <td>{member.id !== user.id && <button className="button secondary small" onClick={() => { action.reset(); setEditing(member) }}>Edit access</button>}</td>
        </tr>)}</tbody></table></div> : !members.error && <Pending />}
    </Panel>
    {editing && <Modal title={editing === 'new' ? 'Add organization member' : `Edit access for ${editing.name}`} onClose={() => { if (!action.busy) setEditing(null) }}>
      <ErrorNotice message={action.error} />
      <form className="stack" onSubmit={submit((form) => action.run(async () => {
        if (editing === 'new') await send('/members', Object.fromEntries(form))
        else await send(`/members/${editing.id}`, { role: form.get('role'), active: form.get('active') === 'on' }, 'PATCH')
        members.reload(); setEditing(null)
      }, 'Member access saved.'))}>
        {editing === 'new' && <MemberFields />}
        <Field label="Role"><select name="role" defaultValue={editing === 'new' ? 'employee' : editing.role}>
          {tenantRoles.map((role) => <option key={role} value={role}>{roleLabels[role]}</option>)}
        </select></Field>
        {editing !== 'new' && <Field label="Active membership"><input name="active" type="checkbox" defaultChecked={editing.active} /></Field>}
        <FormActions label="Save member" busy={action.busy} onCancel={() => setEditing(null)} />
      </form>
    </Modal>}
  </>
}

function SettingsForm({ settings, busy, onSave }: { settings: Settings; busy: boolean; onSave: (body: Settings) => Promise<void> }) {
  const [weights, setWeights] = useState(settings.weights)
  const total = Object.values(weights).reduce((sum, value) => sum + value, 0)
  return <form className="panel-padded bottom stack" onSubmit={submit((form) => onSave({
    weights, minimum_quotes: Number(form.get('minimum_quotes')), minimum_payment_days: Number(form.get('minimum_payment_days')),
    maximum_tax_pct: Number(form.get('maximum_tax_pct')),
  }))}>
    <div className="rules-grid">
      <Field label="Minimum complete quotations"><input name="minimum_quotes" type="number" min={2} max={8} defaultValue={settings.minimum_quotes} required /></Field>
      <Field label="Minimum payment (net days)"><input name="minimum_payment_days" type="number" min={0} max={365} defaultValue={settings.minimum_payment_days} required /></Field>
      <Field label="Maximum tax (%)"><input name="maximum_tax_pct" type="number" min={0} max={100} defaultValue={settings.maximum_tax_pct} required /></Field>
    </div>
    <div><h3>Supplier comparison weights</h3><div className="weights-grid">
      {Object.entries(weights).map(([key, value]) => <Field key={key} label={titleCase(key)}>
        <input type="number" min={0} max={100} value={value} required onChange={(event) => setWeights({ ...weights, [key]: Number(event.target.value) })} /></Field>)}
    </div></div>
    <Hint>Weight total {total} / 100. Weights determine ranking among quotes that pass the enforced controls.</Hint>
    <FormActions label="Save procurement controls" busy={busy} disabled={total !== 100} />
  </form>
}

function MemberFields({ prefix = '' }: { prefix?: string }) {
  return <>
    <Field label={prefix ? 'Administrator name' : 'Name'}><input name={`${prefix}name`} required maxLength={160} /></Field>
    <Field label={prefix ? 'Administrator email' : 'Email'}><input name={`${prefix}email`} type="email" required maxLength={160} /></Field>
    <Field label="Password"><input name={`${prefix}password`} type="password" required minLength={10} maxLength={150} autoComplete="new-password" /></Field>
  </>
}

export function Platform() {
  const organizations = useResource<Organization[]>('/platform/organizations')
  const action = useAction()
  const [create, setCreate] = useState(false)
  return <>
    <PageHeader title="Organizations" description="Provision independent workspaces and their first organization administrators."
      actions={<button className="button primary" onClick={() => { action.reset(); setCreate(true) }}><Plus size={18} /> New organization</button>} />
    <ErrorNotice message={organizations.error} /><Success message={action.success} />
    <Panel className="table-panel">
      {organizations.data?.length ? <div className="table-wrap"><table><thead><tr><th>Organization</th><th>Members</th><th>Created</th></tr></thead>
        <tbody>{organizations.data.map((org) => <tr key={org.id}><td><div className="table-with-icon"><span className="record-icon"><Building2 size={17} /></span>
          <div><strong>{org.name}</strong><small>{org.slug}</small></div></div></td><td>{org.members}</td><td>{dateLabel(org.created_at, true)}</td></tr>)}</tbody>
      </table></div> : organizations.data ? <Empty label="No organizations" /> : !organizations.error && <Pending />}
    </Panel>
    {create && <Modal title="Create organization" onClose={() => { if (!action.busy) setCreate(false) }}>
      <ErrorNotice message={action.error} />
      <form className="stack" onSubmit={submit((form) => action.run(async () => {
        await send('/platform/organizations', { name: form.get('name'), slug: form.get('slug'), admin: {
          name: form.get('admin_name'), email: form.get('admin_email'), password: form.get('admin_password'), role: 'org_admin' as Role,
        } }); organizations.reload(); setCreate(false)
      }, 'Organization and administrator created.'))}>
        <Field label="Organization name"><input name="name" required maxLength={160} /></Field>
        <Field label="Workspace slug"><input name="slug" required pattern="[a-z0-9][a-z0-9\-]{1,39}" maxLength={40} /></Field>
        <MemberFields prefix="admin_" />
        <FormActions onCancel={() => setCreate(false)} label="Create organization" busy={action.busy} />
      </form>
    </Modal>}
  </>
}
