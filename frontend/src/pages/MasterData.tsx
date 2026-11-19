import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../api/auth'
import { useItems } from '../api/items'
import { useMasters } from '../api/masters'
import MasterDialog, { CFG } from '../components/MasterDialog'
import { canApprove, isOic } from '../lib/permissions'
import { getAlerts, inProject } from '../lib/rules'
import type { Item, MasterKind, MasterRow } from '../types'

const ALL: MasterKind[] = ['projects', 'vendors', 'subsystems', 'sites', 'lta_refs', 'departments']
const norm = (s: string) => s.trim().toLowerCase()
const ITEM_KEY: Partial<Record<MasterKind, keyof Item>> = { subsystems: 'sub', sites: 'site', lta_refs: 'lta', departments: 'dept' }
const cnt = (a: Item[], c: string) => a.filter((i) => i.c === c).length

/** Master data: the shared lists behind the register. Projects and vendors open a detail page; the other lists edit in a pop-up. */
export default function MasterData() {
  const items = useItems(), m = useMasters(), { user } = useAuth(), nav = useNavigate(), [params, setParams] = useSearchParams()
  const approver = canApprove(user), oic = isOic(user)
  const KINDS = approver ? ALL : oic ? (['projects'] as MasterKind[]) : (['projects', 'vendors'] as MasterKind[])
  const k0 = params.get('kind') as MasterKind | null
  const kind: MasterKind = k0 && KINDS.includes(k0) ? k0 : 'projects'
  const [q, setQ] = useState(''), [act, setAct] = useState<'' | 'on' | 'off'>('')
  const [dlg, setDlg] = useState<{ row: MasterRow | null } | null>(null)
  const cfg = CFG[kind], linked = kind === 'projects' || kind === 'vendors'
  const mine = (n: string) => items.filter((i) => i.active && (kind === 'projects' ? inProject(i, n) : kind === 'vendors' ? norm(i.vendor) === norm(n) || norm(i.svendor) === norm(n) : norm(String(i[ITEM_KEY[kind]!] ?? '')) === norm(n)))
  const visible = oic && kind === 'projects' ? m.projects.filter((r) => user?.projects.some((p) => norm(p) === norm(r.name))) : m[kind]
  const rows = visible
    .filter((r) => !act || (act === 'on') === r.active)
    .filter((r) => !q || Object.values(r).join(' ').toLowerCase().includes(q.toLowerCase()))
  const tab = (k: MasterKind) => { setParams({ kind: k }); setQ(''); setAct('') }
  const open = (r: MasterRow) => (linked ? nav(`/${kind}/${encodeURIComponent(r.name)}`) : approver && setDlg({ row: r }))
  const inactive = kind === 'vendors' ? 'Not active' : 'Inactive'
  const cols = 3 + cfg.cols.length + (linked ? 4 : 1)
  return (
    <>
      <div className="hd">
        <div><h1>Master data</h1><p className="mu">{approver ? 'Shared lists behind the register. They become the drop-downs when adding items.' : 'Open a project or vendor to see what is in it.'}</p></div>
        {approver && <button className="btn p" onClick={() => setDlg({ row: null })}>+ Add {cfg.one}</button>}
      </div>
      <div className="tabs">{KINDS.map((k) => <button key={k} className={k === kind ? 'on' : ''} onClick={() => tab(k)}>{CFG[k].label} {m[k].length}</button>)}</div>
      <div className="card">
        <div className="row" style={{ margin: '0 0 12px' }}>
          <input className="s" placeholder={`Search ${cfg.label.toLowerCase()}`} value={q} onChange={(e) => setQ(e.target.value)} />
          <select aria-label="Active filter" value={act} onChange={(e) => setAct(e.target.value as '' | 'on' | 'off')} style={{ width: 'auto' }}>
            <option value="">Active and {inactive.toLowerCase()}</option><option value="on">Active only</option><option value="off">{inactive} only</option>
          </select>
        </div>
        <div className="sc"><table>
          <thead><tr><th>{cfg.label.replace(/s$/, '')}</th>{cfg.cols.map(([l]) => <th key={l}>{l}</th>)}{linked ? <><th>Assets</th><th>Licenses</th><th>Spares</th><th>Alerts</th></> : <th>Items</th>}<th>Status</th></tr></thead>
          <tbody>
            {rows.map((r) => {
              const it = mine(r.name)
              return (
                <tr key={r.id} className={linked || approver ? 'rl' : ''} onClick={() => open(r)}>
                  <td><b>{r.name}</b>{kind === 'projects' && r.code ? <small>{String(r.code)}</small> : null}</td>
                  {cfg.cols.map(([l, k]) => <td key={l} style={{ maxWidth: 320 }}>{String(r[k] ?? '') || '—'}</td>)}
                  {linked ? <><td>{cnt(it, 'Asset')}</td><td>{cnt(it, 'License')}</td><td>{cnt(it, 'Spare')}</td><td>{getAlerts(it).length ? <span className="bd am">{getAlerts(it).length}</span> : '—'}</td></> : <td>{it.length}</td>}
                  <td>{r.active ? <span className="bd gr">Active</span> : <span className="bd">{inactive}</span>}</td>
                </tr>
              )
            })}
            {!rows.length && <tr><td colSpan={cols}>{oic && kind === 'projects' ? 'No projects are assigned to you yet. Ask an admin or inventory manager.' : 'Nothing here yet.'}</td></tr>}
          </tbody>
        </table></div>
        <small>{linked ? 'Click a row to see everything in it. ' : approver ? 'Click a row to edit it. ' : ''}Items linked to a record stay in the register when it is made {inactive.toLowerCase()}; it just cannot be chosen for new items.</small>
      </div>
      {dlg && <MasterDialog kind={kind} row={dlg.row} onClose={() => setDlg(null)} />}
    </>
  )
}
