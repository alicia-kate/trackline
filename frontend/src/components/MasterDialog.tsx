import { useState, type FormEvent } from 'react'
import { saveMaster, setMasterActive } from '../api/masters'
import type { MasterKind, MasterRow } from '../types'

export const CFG: Record<MasterKind, { label: string; one: string; cols: [string, string][]; fields: [string, string][] }> = {
  projects: { label: 'Projects', one: 'project', cols: [['Project lead', 'lead']],
    fields: [['name', 'Project name'], ['code', 'Project code'], ['lead', 'Project lead'], ['site', 'Primary site'], ['description', 'Description']] },
  vendors: { label: 'Vendors', one: 'vendor', cols: [['Contact', 'contact'], ['Email', 'email']],
    fields: [['name', 'Vendor name'], ['contact', 'Contact person'], ['email', 'Email'], ['phone', 'Phone']] },
  subsystems: { label: 'Sub systems', one: 'sub system', cols: [['Description', 'description']],
    fields: [['name', 'Sub system name'], ['description', 'Description']] },
  sites: { label: 'Sites', one: 'site', cols: [['Code', 'code'], ['Address', 'address']],
    fields: [['name', 'Site name'], ['code', 'Code'], ['address', 'Address']] },
  lta_refs: { label: 'Client Reference Numbers', one: 'Client Reference Number', cols: [['Description', 'description']],
    fields: [['name', 'Client Reference Number'], ['description', 'Description']] },
  departments: { label: 'Departments', one: 'department', cols: [['Code', 'code'], ['Head', 'head']],
    fields: [['name', 'Department name'], ['code', 'Code'], ['head', 'Department head']] },
}

/** Add or edit one Master data record in a pop-up. `row` is null when adding. */
export default function MasterDialog({ kind, row, onClose }: { kind: MasterKind; row: MasterRow | null; onClose: () => void }) {
  const cfg = CFG[kind], vendor = kind === 'vendors'
  const [form, setForm] = useState<Record<string, string>>(() => Object.fromEntries(cfg.fields.map(([k]) => [k, row ? String(row[k] ?? '') : ''])))
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!form.name?.trim()) return setErr(`${cfg.fields[0][1]} is required.`)
    setBusy(true)
    const r = await saveMaster(kind, { ...form, name: form.name.trim() }, row ? row.name : null)
    setBusy(false)
    r.error ? setErr(r.error) : onClose()
  }
  const toggle = async () => { if (row) { await setMasterActive(kind, row.name, !row.active); onClose() } }
  return (
    <div className="modal" onClick={onClose}>
      <form className="dlg" onClick={(e) => e.stopPropagation()} onSubmit={save} noValidate>
        <h2>{row ? `Edit ${cfg.one}` : `Add ${cfg.one}`}</h2>
        {row && <small>{row.name} · {row.active ? 'Active' : vendor ? 'Not active' : 'Inactive'}</small>}
        <br /><br />
        {cfg.fields.map(([k, l], j) => (
          <div key={k} style={{ marginBottom: 12 }}>
            <label>{l}{j === 0 ? ' *' : ''}</label>
            {k === 'description'
              ? <textarea rows={3} maxLength={1000} value={form[k] ?? ''} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
              : <input value={form[k] ?? ''} readOnly={!!row && k === 'name'} autoFocus={j === 0 && !row} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />}
            {row && k === 'name' && <small>The name cannot change after it is used.</small>}
          </div>
        ))}
        <div className="er">{err}</div>
        <div className="acts">
          {row && <button type="button" className={'btn' + (row.active ? ' d' : '')} onClick={toggle}>{row.active ? (vendor ? 'Mark not active' : 'Deactivate') : (vendor ? 'Mark active' : 'Reactivate')}</button>}
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button className="btn p" disabled={busy}>{row ? 'Save changes' : `Add ${cfg.one}`}</button>
        </div>
      </form>
    </div>
  )
}
