import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { RequestRow } from '../../shared/types'
import { Badge, Empty } from '../../shared/components/ui'
import { code, currency, dateLabel } from '../../shared/format'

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
