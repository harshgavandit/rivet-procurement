import {
  Children, cloneElement, isValidElement, useEffect, useId, useRef, type FormEvent, type ReactElement, type ReactNode,
} from 'react'
import { AlertCircle, ArrowUpRight, Box, Check, CircleHelp, LoaderCircle, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { titleCase } from '../format'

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
