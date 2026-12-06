import { useState } from 'react'
import { ArrowLeft, Plus, Trash2 } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Item, RequestRow } from '../../shared/types'
import { ErrorNotice, Field, FormActions, PageHeader, Panel, Pending, submit } from '../../shared/components/ui'
import { titleCase, todayISO } from '../../shared/format'
import { blankItem } from './items'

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
