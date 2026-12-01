import { AlertTriangle, Captions, Check, CloudOff, Eye, EyeOff, Headphones, Loader2, Lock, LockOpen, Minus, Music, Plus, Save, Video, Volume2, VolumeX } from 'lucide-react'
import { useCallback, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { Button } from '../../components/ui'
import type { SequenceMedia, Timeline, Track } from '../../types/video'
import { fpsLabel, rulerLabel, tickStep, timecode } from './time'
import type { SaveStatus } from './useSequence'

const HEIGHT_KEY = 'aikinz.video.timelineHeight'
const TRACK_H = 46
const HEAD_H = 44
const RULER_H = 26
export const MIN_TIMELINE_H = HEAD_H + RULER_H + 3 * TRACK_H + 8      // never smaller than 3 tracks

function storedHeight(): number {
  try {
    const v = Number(window.localStorage.getItem(HEIGHT_KEY))
    if (Number.isFinite(v) && v >= MIN_TIMELINE_H) return v
  } catch { /* storage unavailable: use the default */ }
  return 300
}

export function SaveIndicator({ status, revision, message }: { status: SaveStatus; revision: number; message: string | null }) {
  const map: Record<SaveStatus, [string, React.ReactNode, string]> = {
    saved: [`Saved · rev ${revision}`, <Check size={13} key="i" />, 'ok'],
    dirty: ['Unsaved changes', <span className="dot" key="i" />, 'warn'],
    saving: ['Saving…', <Loader2 size={13} className="spin" key="i" />, 'muted'],
    retrying: ['Not saved: retrying', <CloudOff size={13} key="i" />, 'err'],
    invalid: ['Not saved', <AlertTriangle size={13} key="i" />, 'err'],
    conflict: ['Changed elsewhere', <AlertTriangle size={13} key="i" />, 'err'],
  }
  const [label, icon, tone] = map[status]
  return (
    <span className={`save-state ${tone}`} role="status" aria-live="polite" title={message ?? label}>
      {icon} {label}
    </span>
  )
}

function trackIcon(t: Track) {
  if (t.kind === 'video') return <Video size={14} />
  if (t.kind === 'caption') return <Captions size={14} />
  return t.role === 'music' ? <Music size={14} /> : <Headphones size={14} />
}

/**
 * The dedicated, resizable timeline panel (PHASE3_PLAN §2.3, amendment A6):
 * ruler, playhead, tracks with their controls, clips and caption cues, all
 * drawn from the saved timeline. Track toggles are real edits that autosave.
 * Adding and arranging clips comes with timeline editing (milestone 3).
 */
export function TimelinePanel({ name, doc, media, durationUs, status, revision, message, onEdit, onSave }: {
  name: string
  doc: Timeline
  media: SequenceMedia[]
  durationUs: number
  status: SaveStatus
  revision: number
  message: string | null
  onEdit: (fn: (d: Timeline) => Timeline) => void
  onSave: () => void
}) {
  const [height, setHeight] = useState(storedHeight)
  const [pps, setPps] = useState(40)                       // pixels per second (zoom)
  const [playheadUs, setPlayheadUs] = useState(0)
  const drag = useRef<{ y: number; h: number } | null>(null)
  const fps = doc.settings.fps

  const persist = (h: number) => { try { window.localStorage.setItem(HEIGHT_KEY, String(Math.round(h))) } catch { /* ignore */ } }
  const clamp = (h: number) => Math.max(MIN_TIMELINE_H, Math.min(Math.round(window.innerHeight * 0.7), h))
  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = { y: e.clientY, h: height }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    if (drag.current) setHeight(clamp(drag.current.h + (drag.current.y - e.clientY)))
  }
  const onUp = () => { if (drag.current) { drag.current = null; persist(height) } }
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
    e.preventDefault()
    const h = clamp(height + (e.key === 'ArrowUp' ? 24 : -24))
    setHeight(h); persist(h)
  }

  const setTrack = useCallback((id: string, patch: Partial<Record<'hidden' | 'locked' | 'muted' | 'solo', boolean>>) =>
    onEdit((d) => ({ ...d, tracks: d.tracks.map((t) => (t.id === id ? { ...t, ...patch } as Track : t)) })), [onEdit])

  const visibleS = Math.max(60, durationUs / 1e6 + 15)
  const width = Math.ceil(visibleS * pps)
  const step = tickStep(pps)
  const ticks: number[] = []
  for (let s = 0; s <= visibleS; s += step) ticks.push(s)
  const mediaById = new Map(media.map((m) => [m.id, m]))
  const empty = doc.tracks.every((t) => (t.kind === 'caption' ? t.cues.length === 0 : t.items.length === 0))

  return (
    <section className="tl-panel" style={{ height }} aria-label="Timeline">
      <div className="tl-resize" role="separator" aria-orientation="horizontal" aria-label="Resize timeline"
        aria-valuenow={height} aria-valuemin={MIN_TIMELINE_H} tabIndex={0}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onKeyDown={onKey} />
      <header className="tl-head">
        <div className="tl-title">
          <strong>{name}</strong>
          <span className="small muted">{doc.settings.width} × {doc.settings.height} · {fpsLabel(fps)} · {timecode(durationUs, fps)}</span>
        </div>
        <div className="tl-tools">
          <span className="tl-timecode" aria-label="Playhead position">{timecode(playheadUs, fps)}</span>
          <Button size="sm" icon aria-label="Zoom out" title="Zoom out" onClick={() => setPps((p) => Math.max(5, p / 1.5))}><Minus size={14} /></Button>
          <Button size="sm" icon aria-label="Zoom in" title="Zoom in" onClick={() => setPps((p) => Math.min(400, p * 1.5))}><Plus size={14} /></Button>
          <SaveIndicator status={status} revision={revision} message={message} />
          <Button size="sm" onClick={onSave} disabled={status === 'saving' || status === 'conflict'} title="Save now and keep this point in the history (Ctrl+S)">
            <Save size={14} /> Save
          </Button>
        </div>
      </header>
      <div className="tl-scroll">
        <div className="tl-grid" style={{ width: width + 176, ['--tl-track-h' as string]: `${TRACK_H}px` }}>
          <div className="tl-corner" />
          <div className="tl-ruler" style={{ width }} role="slider" tabIndex={0} aria-label="Playhead"
            aria-valuemin={0} aria-valuemax={Math.round(visibleS)} aria-valuenow={Math.round(playheadUs / 1e6)}
            aria-valuetext={timecode(playheadUs, fps)}
            onPointerDown={(e) => {
              const r = e.currentTarget.getBoundingClientRect()
              setPlayheadUs(Math.max(0, ((e.clientX - r.left) / pps) * 1e6))
            }}
            onKeyDown={(e) => {
              const frame = 1e6 * fps.den / fps.num
              if (e.key === 'ArrowRight') setPlayheadUs((p) => p + frame)
              if (e.key === 'ArrowLeft') setPlayheadUs((p) => Math.max(0, p - frame))
              if (e.key === 'Home') setPlayheadUs(0)
            }}>
            {ticks.map((s) => (
              <span key={s} className="tl-tick" style={{ left: s * pps }}>{rulerLabel(s, step)}</span>
            ))}
          </div>
          {doc.tracks.map((t) => (
            <div className="tl-row" key={t.id}>
              <div className={`tl-track-head ${t.kind}`}>
                <span className="tl-track-name" title={t.name}>{trackIcon(t)} {t.name}</span>
                <span className="tl-track-btns">
                  {t.kind === 'audio' ? (
                    <>
                      <button type="button" className="tl-tbtn" aria-pressed={t.muted} aria-label={`Mute ${t.name}`}
                        title={t.muted ? 'Unmute' : 'Mute'} onClick={() => setTrack(t.id, { muted: !t.muted })}>
                        {t.muted ? <VolumeX size={13} /> : <Volume2 size={13} />}
                      </button>
                      <button type="button" className="tl-tbtn solo" aria-pressed={t.solo} aria-label={`Solo ${t.name}`}
                        title="Solo" onClick={() => setTrack(t.id, { solo: !t.solo })}>S</button>
                    </>
                  ) : (
                    <button type="button" className="tl-tbtn" aria-pressed={t.hidden} aria-label={`Hide ${t.name}`}
                      title={t.hidden ? 'Show' : 'Hide'} onClick={() => setTrack(t.id, { hidden: !t.hidden })}>
                      {t.hidden ? <EyeOff size={13} /> : <Eye size={13} />}
                    </button>
                  )}
                  <button type="button" className="tl-tbtn" aria-pressed={t.locked} aria-label={`Lock ${t.name}`}
                    title={t.locked ? 'Unlock' : 'Lock'} onClick={() => setTrack(t.id, { locked: !t.locked })}>
                    {t.locked ? <Lock size={13} /> : <LockOpen size={13} />}
                  </button>
                </span>
              </div>
              <div className={`tl-lane ${t.kind}${(t.kind !== 'audio' && t.hidden) || (t.kind === 'audio' && t.muted) ? ' off' : ''}`} style={{ width }}>
                {t.kind === 'caption'
                  ? t.cues.map((c) => (
                    <span key={c.id} className="tl-cue" style={{ left: (c.start_us / 1e6) * pps, width: Math.max(4, ((c.end_us - c.start_us) / 1e6) * pps) }}
                      title={c.text}>{c.text}</span>
                  ))
                  : t.items.map((it) => {
                    const m = mediaById.get(it.media_id)
                    const len = (it.out_us - it.in_us) / it.speed
                    return (
                      <span key={it.id} className={`tl-clip ${t.kind}${m?.removed ? ' missing' : ''}`}
                        style={{ left: (it.start_us / 1e6) * pps, width: Math.max(4, (len / 1e6) * pps) }}
                        title={`${m?.filename ?? 'Missing media'} · ${timecode(len, fps)}`}>
                        {m?.removed && <AlertTriangle size={12} />} {m?.filename ?? 'Missing media'}
                      </span>
                    )
                  })}
              </div>
            </div>
          ))}
          <div className="tl-playhead" style={{ left: 176 + (playheadUs / 1e6) * pps }} aria-hidden="true" />
        </div>
        {empty && (
          <p className="tl-empty small muted">
            This sequence is empty. Adding, trimming and arranging clips is the next part of the Video Studio being
            built; track settings here already save.
          </p>
        )}
      </div>
    </section>
  )
}
