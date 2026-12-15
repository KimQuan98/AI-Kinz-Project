import { AlertTriangle, RotateCcw, Waves } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Button, ProgressBar } from '../../components/ui'
import { api } from '../../services/api'
import { onJobUpdate } from '../../services/socket'
import type { StabiliseState, Timeline, TimelineWarning, VideoItem } from '../../types/video'
import {
  type EditResult, type MediaInfo, LOOK_TYPES, TRANSITION_TYPES, clipBefore, findItem, maxTransitionFrames,
  setTransition, setVisual, swapMedia,
} from './commands'
import { NumberField, SliderField } from './fields'
import { frameOf } from './time'

// M7 (PHASE3_PLAN §4.2, §4.3, §10 M7 G): the transition into a clip, its
// picture (transform, crop, look, colour) and stabilisation. Every change is
// one command → one undo step → autosaved; the server re-validates it.

const pct = (v: number) => `${Math.round(v * 100)} %`

/** The transition into the selected video clip (the cut with the clip before it). */
export function TransitionInspector({ doc, itemId, media, warnings, onCommit, disabled }: {
  doc: Timeline; itemId: string; media: Map<string, MediaInfo>; warnings: TimelineWarning[]
  onCommit: (r: EditResult) => void; disabled?: boolean
}) {
  const f = findItem(doc, itemId)
  if (!f || f.track.kind !== 'video') return null
  const fps = doc.settings.fps
  const prev = clipBefore(doc, itemId)
  const tr = f.item.transition_in
  const max = maxTransitionFrames(doc, itemId)
  const frames = tr ? Math.max(1, frameOf(tr.duration_us, fps)) : Math.min(max, Math.max(1, Math.round((fps.num / fps.den) / 2)))
  const short = warnings.find((w) => w.code === 'handle_short' && w.item === itemId)
  const set = (next: { type: string; frames: number } | null) => onCommit(setTransition(doc, itemId, next, media))
  return (
    <fieldset className="ci-times tr-inspector" aria-label="Transition">
      <legend className="small muted">Transition into this clip</legend>
      {!prev ? (
        <p className="small muted">A transition sits on a cut: place this clip so it starts exactly where another clip on
          the same track ends.</p>
      ) : max === 0 ? (
        <p className="small muted">The clips around this cut are too short for a transition.</p>
      ) : (
        <>
          <label className="ci-field">
            <span>Type</span>
            <select className="select sm" value={tr?.type ?? ''} disabled={disabled}
              onChange={(e) => set(e.target.value ? { type: e.target.value, frames } : null)}>
              <option value="">None (a straight cut)</option>
              {TRANSITION_TYPES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </select>
          </label>
          {tr && (
            <>
              <NumberField label="Length" value={frames} min={1} max={max} step={1} unit={`frames (≤ ${max})`} disabled={disabled}
                onCommit={(v) => set({ type: tr.type, frames: Math.round(v) })} />
              <p className="small muted">Half of it plays before the cut and half after; the clips do not move.</p>
              <Button size="sm" disabled={disabled} onClick={() => set(null)}>Remove the transition</Button>
            </>
          )}
          {short && (
            <div className="notice" role="status" data-testid="handle-short"><AlertTriangle size={14} /> {short.message}</div>
          )}
        </>
      )}
    </fieldset>
  )
}

/** Transform, crop, look and colour of a video clip. */
export function PictureControls({ doc, itemId, media, onCommit, disabled }: {
  doc: Timeline; itemId: string; media: Map<string, MediaInfo>; onCommit: (r: EditResult) => void; disabled?: boolean
}) {
  const f = findItem(doc, itemId)
  if (!f || f.track.kind !== 'video') return null
  const it = f.item as VideoItem
  const look = (it.effects.find((e) => e.op === 'look')?.params.preset as string | undefined) ?? ''
  const c = it.effects.find((e) => e.op === 'color')?.params
  const color = { brightness: Number(c?.brightness ?? 0), contrast: Number(c?.contrast ?? 1), saturation: Number(c?.saturation ?? 1) }
  const v = (p: Parameters<typeof setVisual>[2]) => onCommit(setVisual(doc, itemId, p, media))
  const plain = it.transform.scale === 1 && it.transform.x === 0 && it.transform.y === 0 && it.transform.rotate === 0
    && !it.crop.l && !it.crop.t && !it.crop.r && !it.crop.b && !it.effects.length
  return (
    <>
      <fieldset className="ci-times" aria-label="Position and size">
        <legend className="small muted">Position and size</legend>
        <SliderField label="Scale" value={it.transform.scale} min={0.1} max={4} step={0.05} disabled={disabled}
          format={pct} onCommit={(x) => v({ transform: { scale: x } })} />
        <SliderField label="Left / right" value={it.transform.x} min={-1} max={1} step={0.01} disabled={disabled}
          format={(x) => `${x > 0 ? '+' : ''}${Math.round(x * 100)} % of the width`} onCommit={(x) => v({ transform: { x } })} />
        <SliderField label="Up / down" value={it.transform.y} min={-1} max={1} step={0.01} disabled={disabled}
          format={(x) => `${x > 0 ? '+' : ''}${Math.round(x * 100)} % of the height`} onCommit={(y) => v({ transform: { y } })} />
        <label className="ci-field">
          <span>Rotate</span>
          <select className="select sm" value={it.transform.rotate} disabled={disabled}
            onChange={(e) => v({ transform: { rotate: Number(e.target.value) as VideoItem['transform']['rotate'] } })}>
            <option value={0}>None</option>
            <option value={90}>90° clockwise</option>
            <option value={180}>180°</option>
            <option value={270}>90° counter-clockwise</option>
          </select>
        </label>
      </fieldset>
      <fieldset className="ci-times" aria-label="Crop">
        <legend className="small muted">Crop (from each edge of the file's picture)</legend>
        {(['l', 't', 'r', 'b'] as const).map((k) => (
          <SliderField key={k} label={{ l: 'Left', t: 'Top', r: 'Right', b: 'Bottom' }[k]} value={it.crop[k]} min={0} max={0.45} step={0.01}
            disabled={disabled} format={pct} onCommit={(x) => v({ crop: { [k]: x } })} />
        ))}
      </fieldset>
      <fieldset className="ci-times" aria-label="Look and colour">
        <legend className="small muted">Look and colour</legend>
        <label className="ci-field">
          <span>Look</span>
          <select className="select sm" value={look} disabled={disabled} onChange={(e) => v({ look: e.target.value || null })}>
            <option value="">None</option>
            {LOOK_TYPES.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
          </select>
        </label>
        <SliderField label="Brightness" value={color.brightness} min={-0.5} max={0.5} step={0.01} disabled={disabled}
          format={(x) => `${x > 0 ? '+' : ''}${Math.round(x * 100)}`} onCommit={(x) => v({ color: { ...color, brightness: x } })} />
        <SliderField label="Contrast" value={color.contrast} min={0.5} max={2} step={0.05} disabled={disabled}
          format={pct} onCommit={(x) => v({ color: { ...color, contrast: x } })} />
        <SliderField label="Saturation" value={color.saturation} min={0} max={2} step={0.05} disabled={disabled}
          format={pct} onCommit={(x) => v({ color: { ...color, saturation: x } })} />
        <p className="small muted">Quick preview shows opacity and a filled clip's left / right position only. Scale,
          crop, rotation, the look and colour show in Rendered preview and the export.</p>
      </fieldset>
      {!plain && (
        <Button size="sm" disabled={disabled} onClick={() => v({ transform: { scale: 1, x: 0, y: 0, rotate: 0 }, crop: { l: 0, t: 0, r: 0, b: 0 }, look: null, color: null })}>
          <RotateCcw size={13} /> Reset the picture
        </Button>
      )}
    </>
  )
}

/**
 * Stabilise (video.stabilize): makes a steadier copy of the file as a new version in the project; the original is
 * never changed. "Use the stabilised version" points this clip (and its linked sound) at the copy — one undo step.
 */
export function StabiliseControl({ doc, itemId, media, onCommit, onDone, disabled }: {
  doc: Timeline; itemId: string; media: Map<string, MediaInfo>; onCommit: (r: EditResult) => void
  onDone?: () => void; disabled?: boolean
}) {
  const f = findItem(doc, itemId)
  const mid = f?.item.media_id ?? null
  const isVideo = !!mid && media.get(mid)?.media_type === 'video'
  const [st, setSt] = useState<StabiliseState | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const load = useCallback(() => {
    if (!mid || !isVideo) return
    api.stabilizeStatus(mid).then(setSt).catch(() => setSt(null))
  }, [mid, isVideo])
  // Another file: forget the last one's state (during render, not in an effect), then ask the server.
  const [lastMid, setLastMid] = useState(mid)
  if (lastMid !== mid) { setLastMid(mid); setSt(null); setErr(null) }
  useEffect(() => { load() }, [load])
  const jobId = st?.job?.id
  useEffect(() => onJobUpdate((j) => {
    if (j.id !== jobId) return
    if (j.status === 'completed') { load(); onDone?.() }
    else if (['failed', 'cancelled', 'interrupted'].includes(j.status)) { setErr(j.error_summary ?? j.status); load() }
    else setSt((s) => (s && s.job ? { ...s, job: { ...s.job, status: j.status, progress: j.progress ?? s.job.progress } } : s))
  }), [jobId, load, onDone])
  if (!f || f.track.kind !== 'video' || !isVideo || !mid) return null
  const start = async () => {
    setErr(null)
    try { await api.stabilize(mid); load() } catch (e) { setErr(e instanceof Error ? e.message : String(e)) }
  }
  const ready = st?.stabilised.find((x) => media.has(x.media_id))
  return (
    <fieldset className="ci-times" aria-label="Stabilise">
      <legend className="small muted">Stabilise</legend>
      {st && !st.available ? (
        <p className="small muted">Stabilisation is unavailable: this FFmpeg build has no vidstab filters.</p>
      ) : st?.job ? (
        <div aria-live="polite">
          <span className="small">Stabilising… {Math.round(st.job.progress)} %</span>
          <ProgressBar value={st.job.progress} label="Stabilisation progress" />
        </div>
      ) : (
        <>
          <p className="small muted">Makes a steadier copy of this file (a new version in the project). The original is never
            changed.</p>
          {ready ? (
            <Button size="sm" disabled={disabled} onClick={() => onCommit(swapMedia(doc, itemId, ready.media_id, media))}>
              <Waves size={13} /> Use the stabilised version
            </Button>
          ) : (
            <Button size="sm" disabled={disabled || !st} onClick={() => void start()}><Waves size={13} /> Stabilise</Button>
          )}
        </>
      )}
      {err && <p className="form-error" role="alert">{err}</p>}
    </fieldset>
  )
}
