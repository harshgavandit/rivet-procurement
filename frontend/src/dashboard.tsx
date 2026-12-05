import { useState } from 'react'
import { Activity, ArrowRight, ArrowUpRight, Building2, CalendarDays, Clock3, FileText, ReceiptText, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useResource } from './api'
import type { Metrics, RequestRow, User } from './types'
import { Badge, code, currency, dateLabel, duration, Empty, ErrorNotice, LinkButton, number, PageHeader, Panel, Pending, usdCost } from './ui'

export function RequestTable({ rows, compact = false }: { rows: RequestRow[]; compact?: boolean }) {
  return rows.length ? <div className="table-wrap"><table>
    <thead><tr><th>Request</th><th>Department</th><th>Status</th><th className="numeric">Budget</th>{!compact && <th>Delivery</th>}<th aria-label="Open request" /></tr></thead>
    <tbody>{rows.map((request) => <tr key={request.id}>
      <td><Link to={`/requests/${request.id}`} className="table-primary">{request.title}</Link><small>{code('PR', request.number)}</small></td>
      <td>{request.department}</td><td><Badge status={request.status} /></td>
      <td className="numeric strong">{currency(request.budget)}</td>
      {!compact && <td>{dateLabel(request.delivery_date)}</td>}
      <td><Link to={`/requests/${request.id}`} aria-label={`Open ${request.title}`} className="row-arrow"><ArrowUpRight size={16} /></Link></td>
    </tr>)}</tbody>
  </table></div> : <Empty label="No matching requests" detail="Try changing the search or status filter." />
}

function Spend({ metrics }: { metrics: Metrics }) {
  const [range, setRange] = useState(7)
  const [selected, setSelected] = useState<string | null>(null)
  const series = metrics.spend.slice(-range)
  const max = Math.max(...series.map((point) => Number(point.total)), 100)
  const magnitude = 10 ** Math.floor(Math.log10(max))
  const ceiling = Math.ceil(max / (magnitude / 2)) * (magnitude / 2)
  const highlighted = series.find((point) => point.month === selected)
  const periodTotal = series.reduce((total, point) => total + Number(point.total), 0)
  return <Panel className="spend-panel" title="Spend overview" subtitle="Non-cancelled purchase orders by month" action={
    <select aria-label="Spend period" className="small-select" value={range} onChange={(event) => { setRange(Number(event.target.value)); setSelected(null) }}>
      <option value={7}>Last 7 months</option><option value={3}>Last 3 months</option>
    </select>
  }>
    <div className="spend-summary"><strong>{currency(highlighted?.total ?? periodTotal)}</strong>
      <span>{highlighted ? `${highlighted.month} order spend` : 'Spend in selected period'}</span></div>
    <div className="chart" aria-label="Monthly purchase order spend">
      <div className="axis" aria-hidden="true">{[1, 0.75, 0.5, 0.25, 0].map((mark) => {
        const value = ceiling * mark
        return <span key={mark}>{value >= 1000 ? `$${number(value / 1000)}k` : currency(value)}</span>
      })}</div>
      <div className="plot">
        <div className="gridlines" aria-hidden="true"><i /><i /><i /><i /><i /></div>
        <div className="bars" style={{ gridTemplateColumns: `repeat(${series.length}, 1fr)` }}>
          {series.map((point, index) => <button key={point.month} type="button"
            className={`bar-slot ${selected === point.month || (!selected && index === series.length - 1) ? 'bar-active' : ''}`}
            onFocus={() => setSelected(point.month)} onBlur={() => setSelected(null)}
            onMouseEnter={() => setSelected(point.month)} onMouseLeave={() => setSelected(null)}
            onClick={() => setSelected(point.month)} aria-label={`${point.month}, ${currency(point.total)}`}>
            <span className="bar" style={{ height: `${Math.max(2, Number(point.total) / ceiling * 100)}%` }} />
            <span className="bar-label">{point.month}</span>
          </button>)}
        </div>
      </div>
    </div>
    <div className="spend-footer"><span><i />All-time spend <b>{currency(metrics.expenses)}</b></span>
      <span>Estimated savings <b className="money-positive">{currency(metrics.savings)}</b></span></div>
  </Panel>
}

function AIPulse({ metrics, role }: { metrics: Metrics; role: string }) {
  return <Panel className="ai-panel">
    <div className="ai-heading"><span className="ai-mark"><Sparkles size={19} /></span>
      <span className="provider"><i />{metrics.ai_mode === 'openai' ? 'OpenAI connected' : 'Demo mode'}</span></div>
    <h2>AI operations</h2>
    <p className="ai-description">Usage across your procurement workspace</p>
    <div className="ai-stats">
      <div><span>AI requests</span><strong>{number(metrics.ai_requests)}</strong></div>
      <div><span>Tokens used</span><strong>{number(metrics.tokens)}</strong></div>
      <div><span>Estimated cost</span><strong>{usdCost(metrics.ai_cost)}</strong></div>
      <div><span>Avg. processing time</span><strong>{duration(metrics.processing_ms)}</strong></div>
    </div>
    {metrics.unpriced > 0 && <small>{metrics.unpriced} calls have no configured price.</small>}
    {(role === 'manager' || role === 'org_admin') && <Link to="/operations" className="ai-link">View execution logs <ArrowRight size={15} /></Link>}
  </Panel>
}

export function Dashboard({ user }: { user: User }) {
  const dashboard = useResource<Metrics>('/dashboard')
  const recent = useResource<RequestRow[]>('/requests?limit=5')
  const metrics = dashboard.data
  return <>
    <PageHeader title="Procurement overview" description={`Track requests, supplier activity, and spend across ${user.organization}.`}
      eyebrow={<><CalendarDays size={14} /> {new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric', year: 'numeric' })}</>}
      actions={user.role !== 'approver' && <Link className="button primary" to="/requests/new"><span className="plus">+</span> New request</Link>} />
    <ErrorNotice message={dashboard.error} />
    {!metrics && !dashboard.error && <Pending />}
    {metrics && <>
      <div className="metric-grid">
        {[
          { label: 'Purchase requests', value: metrics.total_requests, icon: FileText, tone: 'green', note: 'Across all statuses', to: '/requests' },
          { label: 'Active suppliers', value: metrics.active_suppliers, icon: Building2, tone: 'blue', note: 'In the supplier directory', to: user.role === 'employee' ? undefined : '/suppliers' },
          { label: 'Pending approvals', value: metrics.pending_approvals, icon: Clock3, tone: 'amber', note: 'Awaiting a human decision', to: '/requests?status=pending_approval' },
          { label: 'Approved purchase orders', value: metrics.approved_orders, icon: ReceiptText, tone: 'lavender', note: 'Issued, acknowledged, or received', to: '/orders' },
        ].map(({ label, value, icon: Icon, tone, note, to }) => <article className="metric" key={label}>
          <div className="metric-top"><span className={`metric-icon ${tone}`}><Icon size={19} strokeWidth={1.8} /></span>
            {to && <Link to={to} className="metric-link" aria-label={`View ${label.toLowerCase()}`}><ArrowUpRight size={17} /></Link>}</div>
          <div className="metric-label">{label}</div><strong>{number(value)}</strong><small>{note}</small>
        </article>)}
      </div>
      <div className="overview-grid"><Spend metrics={metrics} /><AIPulse metrics={metrics} role={user.role} /></div>
    </>}
    <Panel title="Recent purchase requests" subtitle="Latest updates across your accessible requests"
      action={<LinkButton to="/requests">View all requests</LinkButton>} className="table-panel">
      <ErrorNotice message={recent.error} />
      {recent.data ? <RequestTable rows={recent.data} compact /> : !recent.error && <Pending />}
    </Panel>
    <div className="dashboard-footer"><Activity size={14} /> Rivet Procurement · {user.organization}</div>
  </>
}
