// Caption position section (owner amendment A3), directly below Caption style: where ALL captions of the
// sequence sit in the frame.
//  - Nine presets (a 3 × 3 grid): the caption block's corner, edge or centre at the safe margins (5% of
//    the width, the style's vertical margin), so captions stay inside the frame (presetPos).
//  - Fine adjustment: Horizontal (X) and Vertical (Y) sliders with a number field, in % of the frame. They
//    move the point the preset's corner, edge or centre sits on (the anchor is kept).
//  - Reset position: back to where Caption style's Position and Vertical margin put captions.
// Every change is one undoable edit (a slider drag merges into one) that places every caption of every
// unlocked caption track and replaces captions moved on their own (setSequencePosition). One caption can
// still be moved alone by dragging it in the preview.
import { useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { Button } from '../../components/ui'
import type { CaptionTrack, Timeline, TrackPos } from '../../types/video'
import { anchorOf, defaultPos, PRESETS, presetPos, sequencePosition, setSequencePosition, styleOf } from './captionCommands'
import type { EditResult } from './commands'

const pct = (v: number) => String(Math.round(v * 1000) / 10)

function FineControl({ axis, label, hint, value, disabled, onChange, onCommit }: {
  axis: 'x' | 'y'; label: string; hint: string; value: number; disabled: boolean
  onChange: (v: number) => void; onCommit: (v: number) => void
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const commit = () => {
    if (draft == null) return
    const raw = draft.trim()
    setDraft(null)
    const v = Number(raw)
    if (raw === '' || !Number.isFinite(v)) return
    const c = Math.min(100, Math.max(0, v))
    if (c !== Number(pct(value))) onCommit(c / 100)
  }
  const id = `cp-${axis}`
  return (
    <div className="cp-fine-row">
      <label htmlFor={id} title={hint}>{label}</label>
      <input id={id} type="range" min={0} max={100} step={0.5} value={Number(pct(value))} disabled={disabled}
        aria-valuetext={`${pct(value)}%`} data-testid={`caption-pos-${axis}-slider`}
        onChange={(e) => onChange(Number(e.target.value) / 100)} />
      <span className="cp-input">
        <input className="input sm" type="number" min={0} max={100} step={0.1} disabled={disabled} aria-label={`${label} in %`}
          data-testid={`caption-pos-${axis}`} value={draft ?? pct(value)} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); commit() } if (e.key === 'Escape') setDraft(null) }} />
        <span className="muted" aria-hidden="true">%</span>
      </span>
    </div>
  )
}

export function CaptionPositionPanel({ doc, track, onCommit }: {
  doc: Timeline; track: CaptionTrack; onCommit: (r: EditResult, opts?: { group?: string }) => boolean
}) {
  const { pos, mixed, locked, own } = sequencePosition(doc)
  const allLocked = locked > 0 && locked === doc.tracks.filter((t) => t.kind === 'caption').length
  const st = styleOf(track)
  const H = doc.settings.height
  const shown: TrackPos = pos ?? st.pos ?? defaultPos(st, H)
  const current = anchorOf(shown)
  const preset = PRESETS.find((p) => p.anchor === current)!
  const ref = presetPos(current, st, H)
  const exact = ref.x === shown.x && ref.y === shown.y
  const apply = (p: TrackPos | null, group?: string) => onCommit(setSequencePosition(doc, p), group ? { group } : undefined)
  const fine = (axis: 'x' | 'y', v: number, group?: string) => apply({ ...shown, [axis]: Math.round(v * 10_000) / 10_000 }, group)
  const isDefault = !pos && !mixed
  const status = mixed ? 'Caption tracks are placed differently. A preset or value here places all of them.'
    : isDefault ? `Default: ${preset.label.toLowerCase()}, where Caption style puts captions.`
      : `All captions: ${preset.label.toLowerCase()}${exact ? '' : ', adjusted'} (${pct(shown.x)}% across, ${pct(shown.y)}% down).`
  return (
    <details className="cap-section cap-position" open data-testid="caption-position">
      <summary className="meta-title">Caption position</summary>
      <p className="small cp-scope"><strong>All captions in this sequence.</strong>{' '}
        <span className="muted">To move one caption only, select it and drag it in the preview. Choosing a position here again moves it back with the others.</span></p>
      <div className="cp-top">
        <div className="cp-presets" role="group" aria-label="Place all captions" data-testid="caption-presets">
          {PRESETS.map((p) => (
            <button key={p.anchor} type="button" className={`cp-preset${p.anchor === current ? ' current' : ''}`}
              aria-pressed={p.anchor === current} aria-label={p.label} title={p.label} disabled={allLocked}
              data-testid={`caption-preset-${p.anchor}`}
              onClick={() => apply(presetPos(p.anchor, st, H))}><span className="cp-dot" aria-hidden="true" /></button>
          ))}
        </div>
        <p className="small muted" data-testid="caption-pos-status" role="status">
          {status}
          {own > 0 && ` ${own} caption${own === 1 ? ' was' : 's were'} moved on ${own === 1 ? 'its' : 'their'} own; any change here moves ${own === 1 ? 'it' : 'them'} too.`}
          {locked > 0 && ` ${locked} locked caption track${locked === 1 ? ' is' : 's are'} not changed.`}
        </p>
      </div>
      <div className="cp-fine" aria-label="Fine adjustment" role="group">
        <FineControl axis="x" label="Horizontal (X)" hint="0% = left edge, 100% = right edge" value={shown.x} disabled={allLocked}
          onChange={(v) => fine('x', v, 'cap-pos-x')} onCommit={(v) => fine('x', v)} />
        <FineControl axis="y" label="Vertical (Y)" hint="0% = top edge, 100% = bottom edge" value={shown.y} disabled={allLocked}
          onChange={(v) => fine('y', v, 'cap-pos-y')} onCommit={(v) => fine('y', v)} />
      </div>
      <div className="ci-actions">
        <Button size="sm" disabled={allLocked || (isDefault && own === 0)} data-testid="caption-pos-reset"
          title="Put every caption back where Position and Vertical margin in Caption style put it (also captions moved on their own)"
          onClick={() => apply(null)}><RotateCcw size={12} /> Reset position</Button>
      </div>
    </details>
  )
}
