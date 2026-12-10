import { useState } from 'react'

// Inspector fields (M6 S1, shared with the M7 picture and transition controls): each commits once, so one change
// is one undo step.

/** A number field that commits on Enter or when it loses focus (one undo step). */
export function NumberField({ label, value, min, max, step, unit, onCommit, disabled }: {
  label: string; value: number; min: number; max: number; step: number; unit?: string
  onCommit: (v: number) => void; disabled?: boolean
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const commit = () => {
    if (draft == null) return
    const v = Number(draft)
    setDraft(null)
    if (Number.isFinite(v) && v !== value) onCommit(Math.min(max, Math.max(min, v)))
  }
  return (
    <label className="ci-field">
      <span>{label}</span>
      <span className="ci-input">
        <input type="number" className="input sm" min={min} max={max} step={step} disabled={disabled}
          value={draft ?? String(Math.round(value * 1000) / 1000)}
          onChange={(e) => setDraft(e.target.value)} onBlur={commit}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.currentTarget.blur() } if (e.key === 'Escape') setDraft(null) }} />
        {unit && <span className="small muted">{unit}</span>}
      </span>
    </label>
  )
}

/** A slider that previews while dragging and commits once on release. */
export function SliderField({ label, value, min, max, step, format, onCommit, disabled }: {
  label: string; value: number; min: number; max: number; step: number; format: (v: number) => string
  onCommit: (v: number) => void; disabled?: boolean
}) {
  const [draft, setDraft] = useState<number | null>(null)
  const commit = () => { if (draft != null && draft !== value) onCommit(draft); setDraft(null) }
  return (
    <label className="ci-field">
      <span>{label} <span className="muted">{format(draft ?? value)}</span></span>
      <input type="range" min={min} max={max} step={step} disabled={disabled} value={draft ?? value}
        onChange={(e) => setDraft(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit} />
    </label>
  )
}
