// Caption position section (owner amendment A3), directly below Style: where all captions of the sequence
// sit in the frame. Horizontal and Vertical are the centre of the caption in % of the frame (from the left
// and from the top). Typing a value is one undoable edit that places every caption of every unlocked
// caption track there and replaces captions dragged on their own (setSequencePosition). "Reset to default"
// puts them all back where Style's Position and Vertical margin put them. A single caption can still be
// moved alone by dragging it in the preview.
import { useState } from 'react'
import { LocateFixed } from 'lucide-react'
import { Button } from '../../components/ui'
import type { CaptionTrack, Timeline } from '../../types/video'
import { sequencePosition, setSequencePosition, styleOf, stylePlaceCentre } from './captionCommands'
import type { EditResult } from './commands'

const pct = (v: number) => String(Math.round(v * 1000) / 10)

/** One axis in % of the frame (0 … 100). Empty = not set; the placeholder is where the style puts it. */
function PercentInput({ label, title, value, placeholder, disabled, onCommit, testid }: {
  label: string; title: string; value: number | null; placeholder: number; disabled: boolean; onCommit: (v: number) => void; testid: string
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const shown = value == null ? '' : pct(value)
  const commit = () => {
    if (draft == null) return
    const raw = draft.trim()
    setDraft(null)
    if (raw === '') return
    const v = Number(raw)
    if (!Number.isFinite(v)) return
    const c = Math.min(100, Math.max(0, v))
    if (shown === '' || c !== Number(shown)) onCommit(c / 100)
  }
  return (
    <label className="ci-field cs-field">
      <span title={title}>{label}</span>
      <span className="cp-input">
        <input className="input sm" type="number" min={0} max={100} step={0.1} disabled={disabled} data-testid={testid}
          placeholder={pct(placeholder)} value={draft ?? shown} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); commit() } if (e.key === 'Escape') setDraft(null) }} />
        <span className="muted" aria-hidden="true">%</span>
      </span>
    </label>
  )
}

export function CaptionPositionPanel({ doc, track, onCommit }: {
  doc: Timeline; track: CaptionTrack; onCommit: (r: EditResult) => boolean
}) {
  const { pos, mixed, locked, own } = sequencePosition(doc)
  const allLocked = locked > 0 && locked === doc.tracks.filter((t) => t.kind === 'caption').length
  const place = stylePlaceCentre(styleOf(track), doc.settings.height)
  const base = pos ?? styleOf(track).pos ?? place
  const set = (axis: 'x' | 'y', v: number) => onCommit(setSequencePosition(doc, { ...base, [axis]: v }))
  const status = mixed ? 'Caption tracks are placed differently. A value typed here places all of them.'
    : pos ? `All captions are centred ${pct(pos.x)}% from the left and ${pct(pos.y)}% from the top.`
      : 'Default: captions sit where Position and Vertical margin in Style put them.'
  return (
    <details className="cap-section cap-position" open data-testid="caption-position">
      <summary className="meta-title">Caption position</summary>
      <p className="small muted">Moves every caption in this sequence together. To move one caption on its own, select it and drag it in the preview.</p>
      <div className="cs-grid">
        <PercentInput label="From the left" title="Where the middle of each caption sits across the picture: 0% = left edge, 50% = centre, 100% = right edge" value={pos?.x ?? null} placeholder={place.x} disabled={allLocked}
          testid="caption-pos-x" onCommit={(v) => set('x', v)} />
        <PercentInput label="From the top" title="Where the middle of each caption sits down the picture: 0% = top edge, 50% = middle, 100% = bottom edge" value={pos?.y ?? null} placeholder={place.y} disabled={allLocked}
          testid="caption-pos-y" onCommit={(v) => set('y', v)} />
      </div>
      <p className="small muted" data-testid="caption-pos-status" role="status">
        {status}
        {own > 0 && ` ${own} caption${own === 1 ? ' was' : 's were'} moved on ${own === 1 ? 'its' : 'their'} own; a new value moves ${own === 1 ? 'it' : 'them'} too.`}
        {locked > 0 && ` ${locked} locked caption track${locked === 1 ? ' is' : 's are'} not changed.`}
      </p>
      <div className="ci-actions">
        <Button size="sm" disabled={allLocked || (!pos && !mixed && own === 0)} data-testid="caption-pos-reset"
          title="Put every caption back where Position and Vertical margin in Style put it (also undoes captions moved on their own)"
          onClick={() => onCommit(setSequencePosition(doc, null))}><LocateFixed size={12} /> Reset to default</Button>
      </div>
    </details>
  )
}
