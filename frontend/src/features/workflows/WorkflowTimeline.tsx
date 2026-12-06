import { CheckCircle2 } from 'lucide-react'
import type { Workflow } from '../../shared/types'
import { Badge } from '../../shared/components/ui'
import { titleCase } from '../../shared/format'

export function WorkflowTimeline({ workflow }: { workflow: Workflow }) {
  return <div className="timeline">{workflow.stages?.map((stage) => <div className="timeline-row" key={stage.position}>
    <span className={`step-dot ${stage.status === 'succeeded' ? 'complete' : ''}`}>{stage.status === 'succeeded' ? <CheckCircle2 size={15} /> : stage.position + 1}</span>
    <div><strong>{titleCase(stage.name)}</strong>
      <small>{stage.error ? titleCase(stage.error) : stage.attempts ? `${stage.attempts} attempt${stage.attempts > 1 ? 's' : ''}` : stage.status === 'waiting_review' ? 'Waiting for an authorized reviewer' : ' '}</small>
    </div><Badge status={stage.status} />
  </div>)}</div>
}
