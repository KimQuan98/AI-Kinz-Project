import { ArrowDown, ArrowUp, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Button } from '../../components/ui'
import type { AudioTrack, Timeline, Track } from '../../types/video'
import { AUDIO_ROLES, type EditResult, moveTrack, removeTrack, renameTrack, setTrackRole } from './commands'

const ROLE_LABEL: Record<AudioTrack['role'], string> = { dialogue: 'Dialogue', music: 'Music', effects: 'Effects', other: 'Other' }

/**
 * Track settings (Inspector tab, M6 S1): name, role, volume, mute, solo,
 * hide, lock, order and removal. Every change is one undoable command.
 * Caption language and style are edited in the Captions tab (M6 S2); ducking arrives with the audio work.
 */
export function TrackInspector({ doc, trackId, onCommit, onProps }: {
  doc: Timeline
  trackId: string
  onCommit: (r: EditResult) => void
  onProps: (patch: Partial<{ hidden: boolean; locked: boolean; muted: boolean; solo: boolean; gain_db: number }>) => void
}) {
  const t = doc.tracks.find((x) => x.id === trackId)
  const [draft, setDraft] = useState<string | null>(null)
  const [draftGain, setDraftGain] = useState<number | null>(null)
  if (!t) return null
  const same = doc.tracks.filter((x) => x.kind === t.kind)
  const pos = same.indexOf(t)
  const isEmpty = t.kind === 'caption' ? t.cues.length === 0 : t.items.length === 0
  const commitName = () => {
    if (draft == null) return
    const v = draft
    setDraft(null)
    if (v.trim() !== t.name) onCommit(renameTrack(doc, t.id, v))
  }
  const kindText: Record<Track['kind'], string> = {
    video: 'Video. Tracks higher in the list are drawn on top of lower ones.',
    audio: 'Audio. All audio tracks play together.',
    caption: 'Captions. Language, style and the caption list are in the Captions tab.',
  }
  const commitGain = () => {
    if (draftGain != null && t.kind === 'audio' && draftGain !== t.gain_db) onProps({ gain_db: draftGain })
    setDraftGain(null)
  }
  return (
    <div className="meta-block track-inspector" aria-label={`Track settings: ${t.name}`} role="region">
      <h4 className="meta-title">Track</h4>
      <label className="ci-field">
        <span>Name</span>
        <input className="input sm" value={draft ?? t.name} maxLength={80} aria-describedby="ti-name-help"
          onChange={(e) => setDraft(e.target.value)} onBlur={commitName}
          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setDraft(null) }} />
        <span id="ti-name-help" className="small muted">1 to 60 characters. A locked track can still be renamed.</span>
      </label>
      <p className="small muted ti-note">{kindText[t.kind]} {pos + 1} of {same.length} {t.kind} track{same.length === 1 ? '' : 's'}.</p>
      {t.kind === 'audio' && (
        <>
          <label className="ci-field">
            <span>Role</span>
            <select className="select sm" value={t.role} onChange={(e) => onCommit(setTrackRole(doc, t.id, e.target.value as AudioTrack['role']))}>
              {AUDIO_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
            </select>
          </label>
          <label className="ci-field">
            <span>Track volume <span className="muted">{`${(draftGain ?? t.gain_db) > 0 ? '+' : ''}${(draftGain ?? t.gain_db).toFixed(1)} dB`}</span></span>
            <input type="range" min={-60} max={12} step={0.5} value={draftGain ?? t.gain_db}
              aria-valuetext={`${(draftGain ?? t.gain_db).toFixed(1)} decibels`}
              onChange={(e) => setDraftGain(Number(e.target.value))} onPointerUp={commitGain} onKeyUp={commitGain} onBlur={commitGain} />
          </label>
          <label className="check-row"><input type="checkbox" checked={t.muted} onChange={(e) => onProps({ muted: e.target.checked })} /> Mute</label>
          <label className="check-row"><input type="checkbox" checked={t.solo} onChange={(e) => onProps({ solo: e.target.checked })} /> Solo</label>
        </>
      )}
      {t.kind !== 'audio' && (
        <label className="check-row"><input type="checkbox" checked={t.hidden} onChange={(e) => onProps({ hidden: e.target.checked })} /> Hide</label>
      )}
      <label className="check-row"><input type="checkbox" checked={t.locked} onChange={(e) => onProps({ locked: e.target.checked })} /> Lock (no clip on it can be changed)</label>
      <div className="ci-actions" role="group" aria-label="Track order">
        <Button size="sm" disabled={pos === 0} onClick={() => onCommit(moveTrack(doc, t.id, -1))}
          title={t.locked ? 'A locked track cannot be moved' : undefined}><ArrowUp size={13} /> Move up</Button>
        <Button size="sm" disabled={pos === same.length - 1} onClick={() => onCommit(moveTrack(doc, t.id, 1))}
          title={t.locked ? 'A locked track cannot be moved' : undefined}><ArrowDown size={13} /> Move down</Button>
        {(
          <Button size="sm" variant="danger" disabled={!isEmpty || same.length < 2}
            title={!isEmpty ? 'Only an empty track can be removed' : same.length < 2 ? `A sequence keeps at least one ${t.kind} track` : undefined}
            onClick={() => onCommit(removeTrack(doc, t.id))}><Trash2 size={13} /> Remove track</Button>
        )}
      </div>
    </div>
  )
}
