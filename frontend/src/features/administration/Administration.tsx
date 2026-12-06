import { useState } from 'react'
import { Building2, Plus } from 'lucide-react'
import { send } from '../../shared/api'
import { useResource } from '../../shared/hooks/useResource'
import type { Member, Organization, Role, Settings, User } from '../../shared/types'
import {
  Badge, Empty, ErrorNotice, Field, FormActions, Hint, Modal, PageHeader, Panel, Pending, submit, Success,
} from '../../shared/components/ui'
import { dateLabel, initials, titleCase } from '../../shared/format'
import { roleLabels } from '../auth/access'
import { useAction } from '../../shared/hooks/useAction'

const tenantRoles = ['org_admin', 'manager', 'employee', 'approver'] as const

export function OrganizationAdmin({ user }: { user: User }) {
  const settings = useResource<Settings>('/settings')
  const members = useResource<Member[]>('/members')
  const [editing, setEditing] = useState<Member | 'new' | null>(null)
  const action = useAction()
  return <>
    <PageHeader title="Organization settings" description="Manage tenant membership and the procurement controls used in future workflow runs." />
    <ErrorNotice message={settings.error || members.error || (!editing ? action.error : '')} /><Success message={action.success} />
    {settings.data ? <Panel title="Procurement controls" subtitle="Workflows store the rules that were active when they started.">
      <SettingsForm settings={settings.data} busy={action.busy} onSave={(body) => action.run(async () => {
        await send('/settings', body, 'PUT'); settings.reload()
      }, 'Procurement controls saved.')} />
    </Panel> : !settings.error && <Pending />}
    <Panel title="Organization members" className="table-panel" action={<button className="button secondary"
      onClick={() => { action.reset(); setEditing('new') }}><Plus size={16} /> Add member</button>}>
      {members.data ? <div className="table-wrap"><table><thead><tr><th>Member</th><th>Role</th><th>Status</th><th aria-label="Member actions" /></tr></thead>
        <tbody>{members.data.map((member) => <tr key={member.id}><td><div className="table-with-icon"><span className="top-avatar">{initials(member.name)}</span>
          <div><strong>{member.name}</strong><small>{member.email}</small></div></div></td>
          <td>{roleLabels[member.role]}</td><td><Badge status={member.active ? 'active' : 'inactive'} /></td>
          <td>{member.id !== user.id && <button className="button secondary small" onClick={() => { action.reset(); setEditing(member) }}>Edit access</button>}</td>
        </tr>)}</tbody></table></div> : !members.error && <Pending />}
    </Panel>
    {editing && <Modal title={editing === 'new' ? 'Add organization member' : `Edit access for ${editing.name}`} onClose={() => { if (!action.busy) setEditing(null) }}>
      <ErrorNotice message={action.error} />
      <form className="stack" onSubmit={submit((form) => action.run(async () => {
        if (editing === 'new') await send('/members', Object.fromEntries(form))
        else await send(`/members/${editing.id}`, { role: form.get('role'), active: form.get('active') === 'on' }, 'PATCH')
        members.reload(); setEditing(null)
      }, 'Member access saved.'))}>
        {editing === 'new' && <MemberFields />}
        <Field label="Role"><select name="role" defaultValue={editing === 'new' ? 'employee' : editing.role}>
          {tenantRoles.map((role) => <option key={role} value={role}>{roleLabels[role]}</option>)}
        </select></Field>
        {editing !== 'new' && <Field label="Active membership"><input name="active" type="checkbox" defaultChecked={editing.active} /></Field>}
        <FormActions label="Save member" busy={action.busy} onCancel={() => setEditing(null)} />
      </form>
    </Modal>}
  </>
}

function SettingsForm({ settings, busy, onSave }: { settings: Settings; busy: boolean; onSave: (body: Settings) => Promise<void> }) {
  const [weights, setWeights] = useState(settings.weights)
  const total = Object.values(weights).reduce((sum, value) => sum + value, 0)
  return <form className="panel-padded bottom stack" onSubmit={submit((form) => onSave({
    weights, minimum_quotes: Number(form.get('minimum_quotes')), minimum_payment_days: Number(form.get('minimum_payment_days')),
    maximum_tax_pct: Number(form.get('maximum_tax_pct')),
  }))}>
    <div className="rules-grid">
      <Field label="Minimum complete quotations"><input name="minimum_quotes" type="number" min={2} max={8} defaultValue={settings.minimum_quotes} required /></Field>
      <Field label="Minimum payment (net days)"><input name="minimum_payment_days" type="number" min={0} max={365} defaultValue={settings.minimum_payment_days} required /></Field>
      <Field label="Maximum tax (%)"><input name="maximum_tax_pct" type="number" min={0} max={100} defaultValue={settings.maximum_tax_pct} required /></Field>
    </div>
    <div><h3>Supplier comparison weights</h3><div className="weights-grid">
      {Object.entries(weights).map(([key, value]) => <Field key={key} label={titleCase(key)}>
        <input type="number" min={0} max={100} value={value} required onChange={(event) => setWeights({ ...weights, [key]: Number(event.target.value) })} /></Field>)}
    </div></div>
    <Hint>Weight total {total} / 100. Weights determine ranking among quotes that pass the enforced controls.</Hint>
    <FormActions label="Save procurement controls" busy={busy} disabled={total !== 100} />
  </form>
}

function MemberFields({ prefix = '' }: { prefix?: string }) {
  return <>
    <Field label={prefix ? 'Administrator name' : 'Name'}><input name={`${prefix}name`} required maxLength={160} /></Field>
    <Field label={prefix ? 'Administrator email' : 'Email'}><input name={`${prefix}email`} type="email" required maxLength={160} /></Field>
    <Field label="Password"><input name={`${prefix}password`} type="password" required minLength={10} maxLength={150} autoComplete="new-password" /></Field>
  </>
}

export function Platform() {
  const organizations = useResource<Organization[]>('/platform/organizations')
  const action = useAction()
  const [create, setCreate] = useState(false)
  return <>
    <PageHeader title="Organizations" description="Provision independent workspaces and their first organization administrators."
      actions={<button className="button primary" onClick={() => { action.reset(); setCreate(true) }}><Plus size={18} /> New organization</button>} />
    <ErrorNotice message={organizations.error} /><Success message={action.success} />
    <Panel className="table-panel">
      {organizations.data?.length ? <div className="table-wrap"><table><thead><tr><th>Organization</th><th>Members</th><th>Created</th></tr></thead>
        <tbody>{organizations.data.map((org) => <tr key={org.id}><td><div className="table-with-icon"><span className="record-icon"><Building2 size={17} /></span>
          <div><strong>{org.name}</strong><small>{org.slug}</small></div></div></td><td>{org.members}</td><td>{dateLabel(org.created_at, true)}</td></tr>)}</tbody>
      </table></div> : organizations.data ? <Empty label="No organizations" /> : !organizations.error && <Pending />}
    </Panel>
    {create && <Modal title="Create organization" onClose={() => { if (!action.busy) setCreate(false) }}>
      <ErrorNotice message={action.error} />
      <form className="stack" onSubmit={submit((form) => action.run(async () => {
        await send('/platform/organizations', { name: form.get('name'), slug: form.get('slug'), admin: {
          name: form.get('admin_name'), email: form.get('admin_email'), password: form.get('admin_password'), role: 'org_admin' as Role,
        } }); organizations.reload(); setCreate(false)
      }, 'Organization and administrator created.'))}>
        <Field label="Organization name"><input name="name" required maxLength={160} /></Field>
        <Field label="Workspace slug"><input name="slug" required pattern="[a-z0-9][a-z0-9\-]{1,39}" maxLength={40} /></Field>
        <MemberFields prefix="admin_" />
        <FormActions onCancel={() => setCreate(false)} label="Create organization" busy={action.busy} />
      </form>
    </Modal>}
  </>
}
