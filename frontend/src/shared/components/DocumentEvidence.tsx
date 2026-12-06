import { ExternalLink } from 'lucide-react'
import type { Citation, DocumentRecord } from '../types'
import { useResource } from '../hooks/useResource'
import { Badge, ErrorNotice, Modal, Pending } from './ui'
import { titleCase } from '../format'

export function CitationLinks({ citations, onOpen }: { citations: Citation[]; onOpen: (id: string, page: number) => void }) {
  const sources = new Map<string, { citation: Citation; refs: Set<number> }>()
  for (const citation of citations) {
    const key = `${citation.document_id}:${citation.page}`
    const source = sources.get(key)
    if (source) source.refs.add(citation.ref)
    else sources.set(key, { citation, refs: new Set([citation.ref]) })
  }
  return sources.size ? <div className="citations">{[...sources].map(([key, { citation, refs }]) =>
    <button className="citation" key={key} onClick={() => onOpen(citation.document_id, citation.page)}>
      <span>[{[...refs].join(', ')}]</span> {citation.title} · p. {citation.page} <ExternalLink size={12} />
    </button>)}</div> : null
}
export function DocumentViewer({ id, initialPage, onClose }: { id: string; initialPage: number; onClose: () => void }) {
  const result = useResource<DocumentRecord>(`/documents/${id}`)
  const pages = result.data?.pages ?? []
  const extracted = result.data?.extracted
  return <Modal title={result.data?.title || 'Source document'} onClose={onClose} wide>
    <ErrorNotice message={result.error} />
    {!result.data && !result.error && <Pending />}
    {result.data && <>
      <div className="document-meta"><Badge status={result.data.kind} /><span>{result.data.filename}</span></div>
      {extracted && <section className="inset"><strong>Validated commercial facts</strong>
        {extracted.terms.map((term, index) => <p key={index}>{titleCase(term.key)} · {term.value}</p>)}
        {extracted.conditions.map((condition, index) => <p key={index}>{condition}</p>)}
        {extracted.instruction_flag && <p>Instruction-like text was flagged during extraction.</p>}
        {!extracted.terms.length && !extracted.conditions.length && <p>No commercial terms were verified.</p>}
      </section>}
      {pages.map((page, index) => <details key={index} open={initialPage === index + 1}>
        <summary>Page {index + 1}</summary><pre className="source-text">{page}</pre>
      </details>)}
    </>}
  </Modal>
}
