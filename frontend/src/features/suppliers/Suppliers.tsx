import { useState } from 'react'
import { ArrowUpRight, Building2, Plus, Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Supplier, User } from '../../shared/types'
import { Badge, Empty, ErrorNotice, Field, FormActions, Modal, PageHeader, Panel, Pending, submit, Success } from '../../shared/components/ui'
import { buyer } from '../auth/access'
import { code, dateLabel, number } from '../../shared/format'
import { useAction } from '../../shared/hooks/useAction'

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
