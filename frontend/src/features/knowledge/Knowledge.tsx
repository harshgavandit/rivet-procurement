import { useState } from 'react'
import { ArrowRight, ArrowUpRight, BookOpen, Sparkles, Upload } from 'lucide-react'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Answer, DocumentRecord, User } from '../../shared/types'
import { Badge, Empty, ErrorNotice, Field, FormActions, Modal, PageHeader, Panel, Pending, submit, Success } from '../../shared/components/ui'
import { buyer } from '../auth/access'
import { CitationLinks, DocumentViewer } from '../../shared/components/DocumentEvidence'
import { dateLabel } from '../../shared/format'
import { useAction } from '../../shared/hooks/useAction'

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
