import { ArrowLeft, ArrowUpRight, GitBranch } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { useResource } from '../../shared/hooks/useResource'
import { WorkflowTimeline } from './WorkflowTimeline'
import type { Workflow } from '../../shared/types'
import { Badge, Empty, ErrorNotice, PageHeader, Panel, Pending } from '../../shared/components/ui'
import { code, dateLabel, titleCase } from '../../shared/format'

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
