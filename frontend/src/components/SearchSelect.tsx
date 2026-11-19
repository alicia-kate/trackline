import { useState } from 'react'

/** A drop-down you can type into to find an option. Built for long lists such as projects. One choice, or several with `multi`. */
export default function SearchSelect({ options, value, onChange, multi = false, placeholder = 'Search…', emptyLabel = 'None', max = 100 }: {
  options: string[]; value: string[]; onChange: (v: string[]) => void; multi?: boolean; placeholder?: string; emptyLabel?: string; max?: number
}) {
  const [q, setQ] = useState(''), [open, setOpen] = useState(false)
  const all = [...new Set([...options, ...value])]
  const hits = all.filter((o) => !q || o.toLowerCase().includes(q.toLowerCase())).slice(0, max)
  const picked = (o: string) => value.some((v) => v.toLowerCase() === o.toLowerCase())
  const choose = (o: string) => {
    if (multi) onChange(picked(o) ? value.filter((v) => v.toLowerCase() !== o.toLowerCase()) : [...value, o])
    else { onChange(picked(o) ? [] : [o]); setOpen(false) }
    setQ('')
  }
  return (
    <div className="ss" onBlur={() => setOpen(false)}>
      {multi && value.length > 0 && (
        <div className="ss-chips">
          {value.map((v) => <span key={v} className="bd">{v} <button type="button" aria-label={`Remove ${v}`} onMouseDown={(e) => e.preventDefault()} onClick={() => choose(v)}>×</button></span>)}
        </div>
      )}
      <input
        value={open ? q : multi ? q : value[0] ?? ''} placeholder={multi ? (value.length ? 'Add another project…' : placeholder) : (value[0] ?? emptyLabel)}
        onFocus={() => setOpen(true)} onChange={(e) => { setQ(e.target.value); setOpen(true) }}
        onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false); if (e.key === 'Enter') { e.preventDefault(); if (hits[0]) choose(hits[0]) } }}
        role="combobox" aria-expanded={open} autoComplete="off"
      />
      {open && (
        <ul className="ss-list" role="listbox">
          {!multi && <li onMouseDown={(e) => e.preventDefault()} onClick={() => { onChange([]); setOpen(false); setQ('') }}>{emptyLabel}</li>}
          {hits.map((o) => <li key={o} className={picked(o) ? 'on' : ''} onMouseDown={(e) => e.preventDefault()} onClick={() => choose(o)}>{multi && <span>{picked(o) ? '☑' : '☐'}</span>} {o}</li>)}
          {!hits.length && <li className="mu">No match</li>}
        </ul>
      )}
    </div>
  )
}
