import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { errorText } from '../api/client'
import { ALLOWED_EXT, MAX_MB, canPreview, sizeText } from '../api/documents'
import DocViewer from './DocViewer'
import { CONTRACT_DOC_TYPES, contractDocUrl, createContract, deleteContract, deleteContractDoc, listContracts, updateContract, uploadContractDoc, type ContractInput } from '../api/contracts'
import type { Contract, MasterRow } from '../types'

const BLANK: ContractInput = { ref: '', title: '', start: '', end: '', remarks: '' }

/** Vendor contracts: one vendor can have many, each with its own documents. Admins and inventory managers only. */
export default function VendorContracts({ vendor, admin }: { vendor: MasterRow; admin: boolean }) {
  const [list, setList] = useState<Contract[] | null>(null), [err, setErr] = useState(''), [info, setInfo] = useState('')
  const [form, setForm] = useState<ContractInput | null>(null), [editing, setEditing] = useState<Contract | null>(null), [busy, setBusy] = useState(false)
  const [view, setView] = useState<Contract['docs'][number] | null>(null), [docType, setDocType] = useState<string>(CONTRACT_DOC_TYPES[0]), pick = useRef<HTMLInputElement>(null), [target, setTarget] = useState<number | null>(null)
  const load = useCallback(() => listContracts(vendor.id).then((l) => { setList(l); setErr('') }).catch((e) => { setList([]); setErr(errorText(e)) }), [vendor.id])
  useEffect(() => { setList(null); setForm(null); load() }, [load])

  const open = (c: Contract | null) => { setEditing(c); setForm(c ? { ref: c.ref, title: c.title, start: c.start, end: c.end, remarks: c.remarks } : { ...BLANK }); setErr(''); setInfo('') }
  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!form) return
    if (!form.ref.trim()) return setErr('Contract reference is required.')
    setBusy(true)
    try {
      const body = { ...form, ref: form.ref.trim() }
      editing ? await updateContract(editing.id, body, editing.active) : await createContract(vendor.id, body)
      setForm(null); setEditing(null); setInfo('Contract saved. Add its documents below.'); await load()
    } catch (x) { setErr(errorText(x)) }
    setBusy(false)
  }
  const toggle = async (c: Contract) => {
    try { await updateContract(c.id, { ref: c.ref, title: c.title, start: c.start, end: c.end, remarks: c.remarks }, !c.active); await load() } catch (x) { setErr(errorText(x)) }
  }
  const upload = async (files: FileList | null) => {
    if (!files || target == null) return
    setErr(''); setInfo(''); setBusy(true)
    for (const f of Array.from(files)) {
      const ext = f.name.split('.').pop()?.toLowerCase() ?? ''
      if (!ALLOWED_EXT.includes(ext)) { setErr(`${f.name}: allowed types are PDF, JPG, PNG, Excel (xlsx) and Word (docx).`); break }
      if (f.size > MAX_MB * 1024 * 1024) { setErr(`${f.name}: files can be up to ${MAX_MB} MB.`); break }
      try { await uploadContractDoc(target, docType, f); setInfo('Uploaded.') } catch (x) { setErr(`${f.name}: ${errorText(x)}`); break }
    }
    setBusy(false)
    if (pick.current) pick.current.value = ''
    await load()
  }
  const remove = async (id: number, name: string) => {
    if (!window.confirm(`Remove "${name}"? It will be hidden from the list. The file itself stays in the storage folder.`)) return
    try { await deleteContractDoc(id); await load() } catch (x) { setErr(errorText(x)) }
  }
  const removeContract = async (c: Contract) => {
    if (!window.confirm(`Remove contract "${c.ref}"${c.docs.length ? ` and its ${c.docs.length} document${c.docs.length > 1 ? 's' : ''}` : ''}? This cannot be undone. The files stay in the storage folder. To keep the contract but stop using it, choose "Mark not active" instead.`)) return
    try { await deleteContract(c.id); setInfo('Contract removed.'); await load() } catch (x) { setErr(errorText(x)) }
  }
  const set = (k: keyof ContractInput) => (e: { target: { value: string } }) => setForm({ ...form!, [k]: e.target.value })

  return (
    <div className="card">
      <div className="hd" style={{ marginBottom: 6 }}>
        <div><h2>Contracts</h2><small>A vendor can have several contracts. Each one holds its own documents. Only admins and inventory managers can see this.</small></div>
        <button className="btn p" onClick={() => open(null)}>+ Add contract</button>
      </div>
      <input ref={pick} type="file" multiple hidden accept={ALLOWED_EXT.map((x) => '.' + x).join(',')} onChange={(e) => upload(e.target.files)} />
      {form && (
        <form onSubmit={save} noValidate className="card" style={{ background: 'var(--bg, #f7f8fb)' }}>
          <h2>{editing ? 'Edit contract' : 'New contract'}</h2><br />
          <div className="f2">
            <div><label>Contract reference *</label><input value={form.ref} onChange={set('ref')} maxLength={100} /></div>
            <div><label>Title</label><input value={form.title} onChange={set('title')} maxLength={200} placeholder="e.g. Annual maintenance" /></div>
            <div><label>Start date</label><input type="date" value={form.start} onChange={set('start')} /></div>
            <div><label>End date</label><input type="date" value={form.end} onChange={set('end')} /></div>
          </div>
          <label>Remarks</label><textarea rows={2} maxLength={1000} value={form.remarks} onChange={set('remarks')} />
          <div className="acts"><button type="button" className="btn" onClick={() => { setForm(null); setEditing(null); setErr('') }}>Cancel</button><button className="btn p" disabled={busy}>{editing ? 'Save changes' : 'Add contract'}</button></div>
        </form>
      )}
      {err && <div className="er" role="alert">{err}</div>}
      {info && <div className="note" style={{ margin: '10px 0 0' }}>{info}</div>}
      {list === null && <p className="mu">Loading…</p>}
      {list?.length === 0 && !err && !form && <p className="mu">No contracts yet. Use “+ Add contract”.</p>}
      {list?.map((c) => (
        <div key={c.id} className="li v" style={{ opacity: c.active ? 1 : 0.7 }}>
          <div className="row" style={{ margin: 0, justifyContent: 'space-between' }}>
            <span><b style={{ display: 'inline' }}>{c.ref}</b> {c.title && <>· {c.title} </>}<span className={'bd' + (c.active ? ' gr' : '')}>{c.active ? 'Active' : 'Not active'}</span><br />
              <small>{c.start || '—'} to {c.end || 'no end date'}{c.remarks ? ` · ${c.remarks}` : ''}</small></span>
            <span className="row" style={{ margin: 0 }}>
              <button className="btn" onClick={() => open(c)}>Edit</button>
              <button className="btn" onClick={() => toggle(c)}>{c.active ? 'Mark not active' : 'Mark active'}</button>
              {admin && <button className="btn d" onClick={() => removeContract(c)}>Remove</button>}
            </span>
          </div>
          {c.docs.map((d) => (
            <div key={d.id} className="li doc">
              <span style={{ minWidth: 0 }}><b style={{ display: 'inline', wordBreak: 'break-word' }}>{d.name}</b><br /><small>{d.docType} · {sizeText(d.size)} · {d.by} · {d.at}</small></span>
              <span className="row" style={{ margin: 0, flexWrap: 'nowrap' }}>
                {canPreview(d.type) && <button className="btn" onClick={() => setView(d)}>View</button>}
                <a className="btn" href={contractDocUrl(d.id, true)}>Download</a>
                {admin && <button className="btn d" onClick={() => remove(d.id, d.name)}>Remove</button>}
              </span>
            </div>
          ))}
          <div className="row" style={{ margin: '8px 0 0' }}>
            <select aria-label="Document type" value={docType} onChange={(e) => setDocType(e.target.value)} style={{ width: 'auto' }}>{CONTRACT_DOC_TYPES.map((t) => <option key={t}>{t}</option>)}</select>
            <button className="btn" disabled={busy} onClick={() => { setTarget(c.id); setTimeout(() => pick.current?.click(), 0) }}>Add documents</button>
            <small>PDF, JPG, PNG, Excel, Word · up to {MAX_MB} MB each</small>
          </div>
        </div>
      ))}
      {view && <DocViewer name={view.name} type={view.type} url={contractDocUrl(view.id)} downloadUrl={contractDocUrl(view.id, true)} onClose={() => setView(null)} />}
    </div>
  )
}
