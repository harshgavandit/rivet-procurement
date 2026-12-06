import { useState } from 'react'
import { Plus, Search } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useResource } from '../../shared/hooks/useResource'
import { RequestTable } from './RequestTable'
import type { RequestRow, User } from '../../shared/types'
import { ErrorNotice, PageHeader, Panel, Pending } from '../../shared/components/ui'
import { titleCase } from '../../shared/format'

const requestStates = ['draft', 'submitted', 'in_review', 'pending_approval', 'approved', 'rejected', 'ordered']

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
