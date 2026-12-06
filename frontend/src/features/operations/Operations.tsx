import { useState } from 'react'
import { ArrowUpRight, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Citation, Order, TraceRow } from '../../shared/types'
import { Badge, Empty, ErrorNotice, PageHeader, Panel, Pending, submit } from '../../shared/components/ui'
import { CitationLinks, DocumentViewer } from '../../shared/components/DocumentEvidence'
import { currency, dateLabel, duration, number, titleCase, usdCost } from '../../shared/format'
import { useAction } from '../../shared/hooks/useAction'

type ToolResponse = {
  tool: string
  result: {
    citations?: Citation[]
    approved?: Order['snapshot']
    name?: string
    category?: string
    rating?: number
    on_time_pct?: number
  }
}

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
