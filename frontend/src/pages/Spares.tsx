import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import { useItems } from '../api/items'
import { useAuth } from '../api/auth'
import { canWrite } from '../lib/permissions'
import { Kpi } from '../components/Badges'
import ActionDialog from '../components/ActionDialog'
import StockLog from '../components/StockLog'
import SearchSelect from '../components/SearchSelect'
import { inProject, projectNames } from '../lib/rules'
import type { ActionKey, Item } from '../types'

const EMPTY = { q: '', p: '', l: '', u: '', v: '', o: '', h: '' }

export default function Spares({ embedded = false }: { embedded?: boolean }) {
  const ALL = useItems().filter((i) => i.c === 'Spare' && i.active)
  const [f, setF] = useState(EMPTY)
  const opt = (k: 'site' | 'sub' | 'vendor' | 'oic') => [...new Set(ALL.map((i) => i[k]).filter(Boolean))].sort()
  const S = ALL.filter((i) => (!f.p || inProject(i, f.p)) && (!f.l || i.site === f.l) && (!f.u || i.sub === f.u) && (!f.v || i.vendor === f.v) && (!f.o || i.oic === f.o)
    && (!f.h || (f.h === 'low') === (i.qty <= i.min)) && (!f.q || (i.id + i.desc + i.make + i.model + i.part + i.loc + i.use).toLowerCase().includes(f.q.toLowerCase())))
  const pick = (k: 'l' | 'u' | 'v' | 'o', label: string, a: string[]) => <div><label>{label}</label><select value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}><option value="">All</option>{a.map((x) => <option key={x}>{x}</option>)}</select></div>
  const w = canWrite(useAuth().user)
  const [sel, setSel] = useState<{ i: Item; a: ActionKey } | null>(null), [open, setOpen] = useState<string | null>(null)
  return (
    <>
      {!embedded && <div className="hd"><div><h1>Spares &amp; stock</h1><p className="mu">Control stock balances, movements and reorder thresholds.</p></div>{w && <Link className="btn p" to="/inventory/new" state={{ c: 'Spare' }}>+ Add spare</Link>}</div>}
      <div className="g4">
        <Kpi t="Tracked SKUs" b={S.length} s={`Across ${new Set(S.map((i) => i.site || i.loc)).size} sites / stores`} />
        <Kpi t="Units on hand" b={S.reduce((a, i) => a + i.qty, 0)} s="Current available stock" />
        <Kpi t="At or below threshold" b={S.filter((i) => i.qty <= i.min).length} s="Reorder recommended" />
      </div>
      <div className="card">
        <div className="row" style={{ margin: '0 0 12px' }}><input className="s" placeholder="Search by item ID, name, brand, model, part number or location" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></div>
        <div className="f2">
          <div><label>Project</label><SearchSelect options={projectNames(ALL)} value={f.p ? [f.p] : []} onChange={(x) => setF({ ...f, p: x[0] ?? '' })} placeholder="Search projects…" emptyLabel="All" /></div>
          {pick('l', 'Site', opt('site'))}{pick('u', 'Sub system', opt('sub'))}{pick('v', 'Vendor', opt('vendor'))}{pick('o', 'MSI OIC', opt('oic'))}
          <div><label>Stock health</label><select value={f.h} onChange={(e) => setF({ ...f, h: e.target.value })}><option value="">All</option><option value="low">Low stock</option><option value="ok">Available</option></select></div>
        </div>
        <div className="row" style={{ margin: '12px 0 0' }}><button className="btn" onClick={() => setF(EMPTY)}>Reset filters</button><small>{S.length} of {ALL.length} spares</small></div>
      </div>
      <div className="card"><h2>Stock balances</h2>
        <div className="sc"><table>
          <thead><tr><th>Spare / SKU</th><th>Store</th><th>On hand</th><th>Threshold</th><th>Stock health</th><th></th></tr></thead>
          <tbody>
            {S.map((i) => (
              <Fragment key={i.id}>
              <tr>
                <td><b><Link to={`/inventory/${i.id}`} style={{ textDecoration: 'underline' }}>{i.desc}</Link></b><small>{i.id}</small></td>
                <td>{[i.site, i.loc].filter(Boolean).join(' · ')}</td><td>{i.qty}</td><td>{i.min}</td>
                <td>{i.qty <= i.min ? <span className="bd am">Low stock</span> : <span className="bd gr">Available</span>}</td>
                <td>
                  {w && <><button className="btn" onClick={() => setSel({ i, a: 'in' })}>Stock in</button> <button className="btn" onClick={() => setSel({ i, a: 'out' })}>Stock out</button> </>}
                  <button className="btn" onClick={() => setOpen(open === i.id ? null : i.id)}>{open === i.id ? 'Hide log' : 'Log'}</button>
                </td>
              </tr>
              {open === i.id && <tr><td colSpan={6}><StockLog item={i} bare /></td></tr>}
              </Fragment>
            ))}
            {!S.length && <tr><td colSpan={6}>{ALL.length ? 'No spares match these filters.' : 'No spares yet.'}</td></tr>}
          </tbody>
        </table></div>
      </div>
      {sel && <ActionDialog item={sel.i} action={sel.a} onClose={() => setSel(null)} />}
    </>
  )
}
