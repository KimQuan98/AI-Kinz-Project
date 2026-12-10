import { Link2, Trash2, Unlink2 } from 'lucide-react'
import { useId, useState } from 'react'
import { Button } from '../../components/ui'
import type { AudioItem, AudioTrack, Fps, Timeline, TimelineWarning, VideoItem } from '../../types/video'
import { PictureControls, StabiliseControl, TransitionInspector } from './ClipPicture'
import { type ClipPatch, type EditResult, type MediaInfo, findItem, itemEnd, itemLen, setClipProps, setItemTimes, withLinked } from './commands'
import { NumberField, SliderField } from './fields'
import { parseTime, timecode } from './time'

/**
 * A time field (M6 S1): the keyboard alternative to dragging a clip or its
 * edges. Shows the timecode; accepts h:mm:ss:ff or seconds; commits on Enter
 * or when it loses focus; Escape restores the value.
 */
function TimeField({ label, valueUs, fps, onCommit, disabled, help }: {
  label: string; valueUs: number; fps: Fps; onCommit: (us: number) => void; disabled?: boolean; help: string
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const [bad, setBad] = useState(false)
  const id = useId()
  const commit = () => {
    if (draft == null) return
    const v = parseTime(draft, fps)
    if (v == null) { setBad(true); return }
    setDraft(null); setBad(false)
    if (v !== valueUs) onCommit(v)
  }
  return (
    <label className="ci-field">
      <span>{label}</span>
      <input className="input sm" inputMode="decimal" spellCheck={false} disabled={disabled} value={draft ?? timecode(valueUs, fps)}
        aria-invalid={bad || undefined} aria-describedby={`${id}-h`}
        onChange={(e) => { setDraft(e.target.value); setBad(false) }} onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); commit() }
          if (e.key === 'Escape') { e.preventDefault(); setDraft(null); setBad(false) }
        }} />
      <span id={`${id}-h`} className={`small ${bad ? 'form-error' : 'muted'}`}>{bad ? 'Use h:mm:ss:ff, or seconds such as 12.5.' : help}</span>
    </label>
  )
}

/**
 * Controls for the selected clip (Inspector tab). Each change is one command
 * (commands.setClipProps) → one undo step → autosaved.
 */
export function ClipInspector({ doc, selection, media, onCommit, onTrackGain, onLink, onUnlink, onDelete, warnings = [], onMediaAdded }: {
  doc: Timeline
  /** The last save's warnings (M7: handle_short under the transition). */
  warnings?: TimelineWarning[]
  /** A new file (a stabilised version) was added to the project. */
  onMediaAdded?: () => void
  selection: string[]
  media: Map<string, MediaInfo>
  onCommit: (r: EditResult) => void
  onTrackGain: (trackId: string, db: number) => void
  onLink: () => void
  onUnlink: () => void
  onDelete: () => void
}) {
  const found = selection.map((id) => findItem(doc, id)).filter(Boolean) as NonNullable<ReturnType<typeof findItem>>[]
  if (!found.length) return null
  const fps = doc.settings.fps
  if (found.length > 1) {
    const canLink = found.length === 2 && found.some((f) => f.track.kind === 'video') && found.some((f) => f.track.kind === 'audio')
    return (
      <div className="meta-block">
        <h4 className="meta-title">{found.length} clips selected</h4>
        <div className="ci-actions">
          {canLink && <Button size="sm" onClick={onLink}><Link2 size={13} /> Link</Button>}
          <Button size="sm" variant="danger" onClick={onDelete}><Trash2 size={13} /> Delete</Button>
        </div>
      </div>
    )
  }
  const { item, track } = found[0]!
  const m = media.get(item.media_id)
  const still = m?.media_type === 'image'
  const locked = track.locked
  const patch = (p: ClipPatch) => onCommit(setClipProps(doc, item.id, p, media))
  const linked = item.link ? [...withLinked(doc, [item.id])].filter((x) => x !== item.id).length : 0
  return (
    <div className="meta-block clip-inspector">
      <h4 className="meta-title">Clip</h4>
      <dl className="meta-list">
        <dt>File</dt><dd>{m?.filename ?? 'Missing media'}</dd>
        <dt>Track</dt><dd>{track.name}{locked ? ' (locked)' : ''}</dd>
        <dt>Starts at</dt><dd>{timecode(item.start_us, fps)}</dd>
        <dt>Length</dt><dd>{timecode(itemLen(item), fps)}</dd>
        <dt>Ends at</dt><dd>{timecode(itemEnd(item), fps)}</dd>
        {!still && <><dt>From the file</dt><dd>{timecode(item.in_us, fps)} → {timecode(item.out_us, fps)}</dd></>}
        <dt>Linked</dt><dd>{linked ? `Yes (picture and sound move together)` : 'No'}</dd>
      </dl>
      <fieldset className="ci-times">
        <legend className="small muted">Times{linked ? ' (the linked clip changes too)' : ''}</legend>
        <TimeField label="Start on the timeline" valueUs={item.start_us} fps={fps} disabled={locked}
          help="Moves the clip; its length stays the same." onCommit={(v) => onCommit(setItemTimes(doc, item.id, { start_us: v }, media))} />
        {!still && (
          <TimeField label="In (time in the file)" valueUs={item.in_us} fps={fps} disabled={locked}
            help="Where the clip starts in its file; the clip stays in place and its length changes."
            onCommit={(v) => onCommit(setItemTimes(doc, item.id, { in_us: v }, media))} />
        )}
        <TimeField label={still ? 'Duration' : 'Out (time in the file)'} valueUs={item.out_us} fps={fps} disabled={locked}
          help={still ? 'How long the image is shown.' : 'Where the clip ends in its file.'}
          onCommit={(v) => onCommit(setItemTimes(doc, item.id, { out_us: v }, media))} />
      </fieldset>
      {!still && (
        <NumberField label="Speed" value={item.speed} min={0.25} max={4} step={0.25} unit="×" disabled={locked}
          onCommit={(v) => patch({ speed: v })} />
      )}
      {track.kind === 'audio' ? (
        <>
          <SliderField label="Clip volume" value={(item as AudioItem).gain_db} min={-60} max={24} step={0.5} disabled={locked}
            format={(v) => `${v > 0 ? '+' : ''}${v.toFixed(1)} dB`} onCommit={(v) => patch({ gain_db: v })} />
          <label className="check-row">
            <input type="checkbox" checked={(item as AudioItem).muted} disabled={locked}
              onChange={(e) => patch({ muted: e.target.checked })} /> Mute this clip
          </label>
          <NumberField label="Fade in" value={(item as AudioItem).fade_in_us / 1e6} min={0} max={itemLen(item) / 1e6} step={0.1} unit="s"
            disabled={locked} onCommit={(v) => patch({ fade_in_us: Math.round(v * 1e6) })} />
          <NumberField label="Fade out" value={(item as AudioItem).fade_out_us / 1e6} min={0} max={itemLen(item) / 1e6} step={0.1} unit="s"
            disabled={locked} onCommit={(v) => patch({ fade_out_us: Math.round(v * 1e6) })} />
          <SliderField label={`Track volume (${track.name})`} value={(track as AudioTrack).gain_db} min={-60} max={12} step={0.5}
            format={(v) => `${v > 0 ? '+' : ''}${v.toFixed(1)} dB`} onCommit={(v) => onTrackGain(track.id, v)} />
        </>
      ) : (
        <>
          <SliderField label="Opacity" value={(item as VideoItem).opacity} min={0} max={1} step={0.05} disabled={locked}
            format={(v) => `${Math.round(v * 100)} %`} onCommit={(v) => patch({ opacity: v })} />
          <label className="ci-field">
            <span>Fit in the frame</span>
            <select className="select sm" value={(item as VideoItem).fit} disabled={locked}
              onChange={(e) => patch({ fit: e.target.value as VideoItem['fit'] })}>
              <option value="contain">Fit (bars if needed)</option>
              <option value="cover">Fill (crop if needed)</option>
              <option value="stretch">Stretch</option>
            </select>
          </label>
          <TransitionInspector doc={doc} itemId={item.id} media={media} warnings={warnings} onCommit={onCommit} disabled={locked} />
          <PictureControls doc={doc} itemId={item.id} media={media} onCommit={onCommit} disabled={locked} />
          <StabiliseControl doc={doc} itemId={item.id} media={media} onCommit={onCommit} onDone={onMediaAdded} disabled={locked} />
        </>
      )}
      <div className="ci-actions">
        {item.link && <Button size="sm" onClick={onUnlink} disabled={locked}><Unlink2 size={13} /> Unlink</Button>}
        <Button size="sm" variant="danger" onClick={onDelete} disabled={locked}><Trash2 size={13} /> Delete clip</Button>
      </div>
    </div>
  )
}
