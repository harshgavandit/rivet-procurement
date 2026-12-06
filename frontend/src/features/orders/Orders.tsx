import { useState } from 'react'
import { ArrowLeft, ArrowUpRight, FileText } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Order, User } from '../../shared/types'
import { Badge, Empty, ErrorNotice, FormActions, Modal, PageHeader, Panel, Pending, submit, Success } from '../../shared/components/ui'
import { buyer } from '../auth/access'
import { CitationLinks, DocumentViewer } from '../../shared/components/DocumentEvidence'
import { code, currency, dateLabel, titleCase } from '../../shared/format'
import { useAction } from '../../shared/hooks/useAction'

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
