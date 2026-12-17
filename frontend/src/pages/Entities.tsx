import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../api/auth'
import { errorText } from '../api/client'
import { canPreview, fileUrl, listDocumentsBy, sizeText } from '../api/documents'
import DocViewer from '../components/DocViewer'
import MasterDialog from '../components/MasterDialog'
import { useItems } from '../api/items'
import { useMasters } from '../api/masters'
import ShareDoc from '../components/ShareDoc'
import { DueCell, StatusBadge } from '../components/Badges'
import { canApprove, canSeeDocuments, isAdmin, isOic } from '../lib/permissions'
import VendorContracts from '../components/VendorContracts'
import { getAlerts, inProject } from '../lib/rules'
import type { Attachment, Category, Item } from '../types'

type Kind = 'projects' | 'vendors'
const KEY = { projects: 'project', vendors: 'vendor' } as const
const TITLE = { projects: 'Projects', vendors: 'Vendors' } as const
const ONE = { projects: 'project', vendors: 'vendor' } as const
const norm = (s: string) => s.trim().toLowerCase()
const FIELDS: Record<Kind, [string, string][]> = {
  projects: [['Project code', 'code'], ['Project lead', 'lead'], ['Primary site', 'site']],
  vendors: [['Contact person', 'contact'], ['Email', 'email'], ['Phone', 'phone']],
}
const CATS: [string, string][] = [['', 'All'], ['Asset', 'Assets'], ['License', 'Software licenses'], ['Spare', 'Spares']]
const cnt = (a: Item[], c: Category) => a.filter((i) => i.c === c).length

export function EntityDetail({ kind }: { kind: Kind }) {
  const { name = '' } = useParams(), items = useItems(), m = useMasters(), { user } = useAuth(), nav = useNavigate()
  const key = KEY[kind]
  const mine = items.filter((i) => (kind === 'projects' ? inProject(i, name) : norm(i.vendor) === norm(name) || norm(i.svendor) === norm(name))), live = mine.filter((i) => i.active)
  const row = m[kind].find((r) => norm(r.name) === norm(name))
  const [tab, setTab] = useState(''), [edit, setEdit] = useState(false), [view, setView] = useState<Attachment | null>(null), [docs, setDocs] = useState<Attachment[] | null>(null), [err, setErr] = useState(''), [share, setShare] = useState<Attachment | null>(null)
  const load = useCallback(() => listDocumentsBy({ [key]: name }).then(setDocs).catch((e) => { setDocs([]); setErr(errorText(e)) }), [key, name])
  const seeDocs = canSeeDocuments(user)
  useEffect(() => { setErr(''); if (!seeDocs) return setDocs([]); setDocs(null); load() }, [load, seeDocs])
  const shown = mine.filter((i) => !tab || i.c === tab)
  const locked = isOic(user) && kind === 'projects' && !user?.projects.some((p) => norm(p) === norm(name))
  const fields = FIELDS[kind].filter(([, k]) => row?.[k])
  const desc = kind === 'projects' ? String(row?.description ?? '') : ''
  return (
    <>
      <div className="hd">
        <div><h1>{name}</h1><p className="mu"><Link to={`/master-data?kind=${kind}`} style={{ textDecoration: 'underline' }}>Master data</Link> / {TITLE[kind]} / {name}{row && kind === 'vendors' ? <> · <span className={'bd' + (row.active ? ' gr' : '')}>{row.active ? 'Active' : 'Not active'}</span></> : row && !row.active ? ' · Inactive' : ''}</p></div>
        <div className="row" style={{ margin: 0 }}>
          {canApprove(user) && row && <button className="btn p" onClick={() => setEdit(true)}>Edit details</button>}
          <button className="btn" onClick={() => nav(`/master-data?kind=${kind}`)}>Back to {TITLE[kind].toLowerCase()}</button>
        </div>
      </div>
      {locked && <div className="note">You are not assigned to this project, so its items and documents are hidden. You can request access from the Inventory page.</div>}
      {(fields.length > 0 || desc) && (
        <div className="card">
          {desc && <p style={{ margin: '0 0 ' + (fields.length ? 12 : 0) + 'px', whiteSpace: 'pre-wrap' }}>{desc}</p>}
          {fields.length > 0 && <div className="kv" style={{ margin: 0 }}>{fields.map(([l, k]) => <div key={k}><span>{l}</span>{String(row?.[k])}</div>)}</div>}
        </div>
      )}
      <div className="card">
        <h2>Inventory</h2>
        <div className="tabs" style={{ margin: '8px 0 0' }}>{CATS.map(([c, t]) => <button key={c} className={tab === c ? 'on' : ''} onClick={() => setTab(c)}>{t} {mine.filter((i) => !c || i.c === c).length}</button>)}</div>
        <div className="sc"><table>
          <thead><tr><th>Item</th><th>Category</th><th>{kind === 'projects' ? 'Vendor' : 'Project'}</th><th>OIC / current user</th><th>Status</th><th>Renewal / warranty</th><th>Alerts</th></tr></thead>
          <tbody>
            {shown.map((i) => (
              <tr key={i.id} className="rl" onClick={() => nav(`/inventory/${i.id}`)}>
                <td><b>{i.desc}</b><small>{i.id}</small></td><td>{i.c}</td><td>{(kind === 'projects' ? i.vendor : i.projects.join(', ')) || '—'}</td>
                <td>{i.oic || '—'}<br /><small>{i.user || 'Unassigned'}</small></td>
                <td><StatusBadge s={i.status} />{!i.active && <> <span className="bd">Record disabled</span></>}</td><td><DueCell i={i} /></td>
                <td>{(() => { const a = getAlerts([i]); return a.length ? a.map((x) => <span key={x.k} className="bd am" style={{ marginRight: 4 }}>{x.k}</span>) : '—' })()}</td>
              </tr>
            ))}
            {!shown.length && <tr><td colSpan={7}>No items yet.</td></tr>}
          </tbody>
        </table></div>
      </div>
      {kind === 'vendors' && row && canApprove(user) && <VendorContracts vendor={row} admin={isAdmin(user)} />}
      {seeDocs && <div className="card">
        <h2>Documents</h2><small>Every document on an item in this {kind === 'projects' ? 'project' : 'vendor'}. A document linked to several items is listed once.</small>
        {err && <div className="er" role="alert">{err}</div>}
        {docs === null && <p className="mu">Loading…</p>}
        {docs && docs.length > 0 && (
          <div className="sc"><table>
            <thead><tr><th>Document</th><th>Linked items</th><th>Added</th><th /></tr></thead>
            <tbody>
              {docs.map((a) => (
                <tr key={a.id}>
                  <td style={{ wordBreak: 'break-word' }}><b>{a.name}</b>{a.status === 'pending' && <> <span className="bd am">Waiting for approval</span></>}<small>{a.docType} · {sizeText(a.size)}</small></td>
                  <td>{a.items.slice(0, 4).map((id) => <Link key={id} className="chip" to={`/inventory/${id}`}>{id}</Link>)}{a.items.length > 4 && <small> +{a.items.length - 4} more</small>}</td>
                  <td>{a.by}<small>{a.at}</small></td>
                  <td><span className="row" style={{ margin: 0, flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                    {canPreview(a.type) && <button className="btn" onClick={() => setView(a)}>View</button>}
                    <a className="btn" href={fileUrl(a.id, true)}>Download</a>
                    {canApprove(user) && a.status === 'active' && <button className="btn" onClick={() => setShare(a)}>Share</button>}
                  </span></td>
                </tr>
              ))}
            </tbody>
          </table></div>
        )}
        {docs?.length === 0 && !err && <p className="mu">No documents yet. Upload them on an item and they show up here.</p>}
      </div>}
      {view && <DocViewer name={view.name} type={view.type} url={fileUrl(view.id)} downloadUrl={fileUrl(view.id, true)} onClose={() => setView(null)} />}
      {edit && row && <MasterDialog kind={kind} row={row} onClose={() => setEdit(false)} />}
      {share && <ShareDoc doc={share} onClose={() => setShare(null)} onChanged={load} />}
    </>
  )
}
