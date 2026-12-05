import { Children, cloneElement, isValidElement, useEffect, useId, useRef, type FormEvent, type ReactElement, type ReactNode } from 'react'
import { AlertCircle, ArrowUpRight, Box, Check, CircleHelp, ExternalLink, LoaderCircle, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Citation, DocumentRecord, Scalar } from './types'
import { useResource } from './api'

export const titleCase = (text: string) => text.replace(/_/g, ' ').replace(/^./, (letter) => letter.toUpperCase())
export const roleLabels = { super_admin: 'Super Admin', org_admin: 'Organization Admin', manager: 'Procurement Manager', employee: 'Employee', approver: 'Approver' }
export const currency = (n: Scalar, cents = false) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', maximumFractionDigits: cents ? 2 : 0, minimumFractionDigits: cents ? 2 : 0,
}).format(Number(n))
export const number = (n: Scalar) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(Number(n))
export const usdCost = (n: Scalar) => {
  const value = Number(n)
  return `$${value.toFixed(value === 0 || value >= 1 ? 2 : 8)}`
}
export const duration = (n: Scalar) => Number(n) >= 1000 ? `${(Number(n) / 1000).toFixed(1)} s` : `${number(n)} ms`
export const dateLabel = (date: string, year = false) => new Date(date.length === 10 ? `${date}T00:00:00` : date)
  .toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(year ? { year: 'numeric' } : {}) })
export const code = (prefix: string, value: number) => `${prefix}-${String(value).padStart(4, '0')}`
export const initials = (name: string) => name.split(/\s+/).slice(0, 2).map((word) => word[0]?.toUpperCase()).join('')
export const todayISO = () => {
  const date = new Date()
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
export const buyer = (role: string) => role === 'org_admin' || role === 'manager'
export const reviewer = (role: string) => role === 'org_admin' || role === 'approver'

export function Badge({ status }: { status: string }) {
  const labels: Record<string, string> = { pending_approval: 'Pending approval', in_review: 'In review',
    waiting_review: 'Awaiting review', needs_correction: 'Needs correction', quote_corrected: 'Quote corrected' }
  return <span className={`badge status-${status}`}><i />{labels[status] || titleCase(status)}</span>
}
export function PageHeader({ title, description, actions, eyebrow }: { title: string; description?: string; actions?: ReactNode; eyebrow?: ReactNode }) {
  return <header className="page-header"><div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h1>{title}</h1>
    {description && <p>{description}</p>}</div>{actions && <div className="page-actions">{actions}</div>}</header>
}
export function Panel({ title, action, children, className = '', subtitle }: { title?: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}>{title && <div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>}{children}</section>
}
export function ErrorNotice({ message }: { message?: string }) {
  return message ? <div className="notice error" role="alert"><AlertCircle size={17} /><span>{message}</span></div> : null
}
export function Success({ message }: { message?: string }) {
  return message ? <div className="notice success" role="status"><Check size={17} /><span>{message}</span></div> : null
}
export function Pending() { return <div className="pending" role="status"><LoaderCircle className="spin" size={18} /> Loading workspace…</div> }
export function Empty({ label = 'No records yet', detail }: { label?: string; detail?: string }) {
  return <div className="empty"><Box size={25} /><strong>{label}</strong>{detail && <p>{detail}</p>}</div>
}
export function LinkButton({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="text-link">{children}<ArrowUpRight size={15} /></Link>
}
export function Field({ label, children, className = '' }: { label: string; children: ReactNode; className?: string }) {
  const id = useId()
  return <div className={`field ${className}`}><label htmlFor={id}>{label}</label>
    {Children.map(children, (child) => isValidElement(child) && ['input', 'select', 'textarea'].includes(String(child.type))
      ? cloneElement(child as ReactElement<{ id?: string }>, { id }) : child)}
  </div>
}
export function Modal({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => { dialog?.close() }
  }, [])
  return <dialog ref={ref} className={wide ? 'modal wide' : 'modal'} onCancel={(event) => { event.preventDefault(); onClose() }}>
    <div className="modal-head"><h2>{title}</h2><button className="icon-button" aria-label="Close dialog" onClick={onClose}><X size={20} /></button></div>
    <div className="modal-content">{children}</div>
  </dialog>
}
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
export function FormActions({ onCancel, label, busy, disabled }: { onCancel?: () => void; label: string; busy?: boolean; disabled?: boolean }) {
  return <div className="form-actions">{onCancel && <button className="button secondary" type="button" onClick={onCancel}>Cancel</button>}
    <button className="button primary" type="submit" disabled={busy || disabled}>{busy && <LoaderCircle size={15} className="spin" />}{label}</button></div>
}
export const submit = (action: (form: FormData) => Promise<void>) => (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault()
  void action(new FormData(event.currentTarget))
}
export function Hint({ children }: { children: ReactNode }) {
  return <div className="hint"><CircleHelp size={16} />{children}</div>
}
