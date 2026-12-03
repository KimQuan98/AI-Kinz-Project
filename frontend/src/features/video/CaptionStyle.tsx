// Caption style panel (PHASE3_M6_PLAN.md §3.3, §4): font (the three bundled
// families), size, bold, text colour, outline colour and width, box with
// colour and opacity, position, vertical margin and characters per line.
// Ranges are the schema's; side margins are fixed at 5% of the width. Each
// change is one undoable command.
import { useState } from 'react'
import type { CaptionTrack, Timeline } from '../../types/video'
import { type CaptionStyle, FONT_CHOICES, STYLE_RANGES, setCaptionStyle, styleOf } from './captionCommands'
import type { CaptionFontState } from './captionFonts'
import type { EditResult } from './commands'

function NumberInput({ label, value, range, step = 1, disabled, onCommit, suffix }: {
  label: string; value: number; range: readonly [number, number]; step?: number; disabled: boolean
  onCommit: (v: number) => void; suffix?: string
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const commit = () => {
    if (draft == null) return
    const v = Number(draft)
    setDraft(null)
    if (Number.isFinite(v) && v !== value) onCommit(Math.min(range[1], Math.max(range[0], v)))
  }
  return (
    <label className="ci-field cs-field">
      <span>{label}{suffix ? <span className="muted"> ({suffix})</span> : null}</span>
      <input className="input sm" type="number" min={range[0]} max={range[1]} step={step} disabled={disabled}
        value={draft ?? String(value)} onChange={(e) => setDraft(e.target.value)} onBlur={commit}
        onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); commit() } if (e.key === 'Escape') setDraft(null) }} />
    </label>
  )
}

function ColorInput({ label, value, disabled, onCommit }: { label: string; value: string; disabled: boolean; onCommit: (v: string) => void }) {
  return (
    <label className="ci-field cs-field cs-color">
      <span>{label}</span>
      <input type="color" value={value.toLowerCase()} disabled={disabled} aria-label={label}
        onChange={(e) => onCommit(e.target.value.toUpperCase())} />
    </label>
  )
}

export function CaptionStylePanel({ doc, track, fonts, onCommit }: {
  doc: Timeline; track: CaptionTrack; fonts: CaptionFontState; onCommit: (r: EditResult, opts?: { group?: string }) => boolean
}) {
  const st = styleOf(track)
  const off = track.locked
  const set = (patch: Partial<CaptionStyle>, group?: string) => onCommit(setCaptionStyle(doc, track.id, patch), group ? { group } : undefined)
  return (
    <details className="cap-section cap-style" open>
      <summary className="meta-title">Style</summary>
      <div className="cs-grid">
        <label className="ci-field cs-field cs-wide">
          <span>Font</span>
          <select className="select sm" value={st.font} disabled={off} onChange={(e) => set({ font: e.target.value as CaptionStyle['font'] })}>
            {FONT_CHOICES.map((f) => <option key={f.value} value={f.value}>{f.label}</option>)}
          </select>
        </label>
        <NumberInput label="Size" value={st.size} range={STYLE_RANGES.size} disabled={off} onCommit={(v) => set({ size: v })} suffix="at the sequence height" />
        <label className="check-row cs-field"><input type="checkbox" checked={st.bold} disabled={off} onChange={(e) => set({ bold: e.target.checked })} /> Bold</label>
        <ColorInput label="Text colour" value={st.color} disabled={off} onCommit={(v) => set({ color: v }, `cap-color:${track.id}`)} />
        <ColorInput label="Outline colour" value={st.outline} disabled={off || st.box} onCommit={(v) => set({ outline: v }, `cap-outline:${track.id}`)} />
        <NumberInput label={st.box ? 'Box padding' : 'Outline width'} value={st.outline_px} range={STYLE_RANGES.outline_px} disabled={off} onCommit={(v) => set({ outline_px: v })} suffix="px" />
        <label className="check-row cs-field"><input type="checkbox" checked={st.box} disabled={off} onChange={(e) => set({ box: e.target.checked })} /> Box behind the text</label>
        <ColorInput label="Box colour" value={st.box_color} disabled={off || !st.box} onCommit={(v) => set({ box_color: v }, `cap-box:${track.id}`)} />
        <NumberInput label="Box opacity" value={Math.round(st.box_opacity * 100)} range={[0, 100]} disabled={off || !st.box}
          onCommit={(v) => set({ box_opacity: Math.round(v) / 100 })} suffix="%" />
        <label className="ci-field cs-field">
          <span>Position</span>
          <select className="select sm" value={st.position} disabled={off} onChange={(e) => set({ position: e.target.value as CaptionStyle['position'] })}>
            <option value="bottom">Bottom</option><option value="middle">Middle</option><option value="top">Top</option>
          </select>
        </label>
        <NumberInput label="Vertical margin" value={st.margin_v} range={STYLE_RANGES.margin_v} disabled={off || st.position === 'middle'} onCommit={(v) => set({ margin_v: v })} suffix="px" />
        <NumberInput label="Characters per line" value={st.max_chars_per_line} range={STYLE_RANGES.max_chars_per_line} disabled={off}
          onCommit={(v) => set({ max_chars_per_line: v })} suffix="reading rule" />
      </div>
      <p className="small muted">Side margins are 5% of the width. Lines break only where the caption has a line break.
        {fonts.status === 'failed' && ` ${fonts.reason ?? 'A caption font did not load'}: the preview uses a fallback.`}
        {' '}Caption preview: final rendering (M7) uses the same font files.</p>
    </details>
  )
}
