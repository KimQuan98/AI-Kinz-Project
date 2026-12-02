import {
  AlertTriangle, Captions, Check, CloudOff, Eye, EyeOff, Headphones, Link2, Loader2, Lock, LockOpen, Magnet, Maximize2, Minus,
  Music, Plus, Redo2, Save, ScanSearch, Scissors, Trash2, Undo2, Unlink2, Video, Volume2, VolumeX,
} from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { Button } from '../../components/ui'
import type { PrepareStatus, Timeline, Track } from '../../types/video'
import { ClipFilmstrip, ClipWaveform } from './ClipVisuals'
import {
  type EditResult, type Item, type MediaInfo, itemEnd, itemLen, moveClips, sequenceEnd, snapDelta, snapPoints, trimClip, withLinked,
} from './commands'
import { fpsLabel, rulerLabel, tickStep, timecode } from './time'
import type { SaveStatus } from './useSequence'
import { fitPps, loadView, saveView, wheelFactor, zoomAt } from './zoom'
import { type ClipMark, markGeometry } from './analysisMarks'
import { loadMarksVisible, saveMarksVisible } from './analysisControls'
import { CLICK_SLOP_PX, nearPlayhead, trackPress } from './playheadDrag'
import { type PlanShading, shadeGeometry } from './planOverlay'
import { visibleCues, visibleItems, visibleTicks, visibleWindow } from './virtual'

const HEIGHT_KEY = 'aikinz.video.timelineHeight'
const SNAP_KEY = 'aikinz.video.snap'
const TRACK_H = 52
const HEAD_H = 44
const RULER_H = 26
const EDGE_PX = 7                 // trim handle width
const SNAP_PX = 8
export const MIN_TIMELINE_H = HEAD_H + RULER_H + 3 * TRACK_H + 8      // never smaller than 3 tracks

function storedHeight(): number {
  try {
    const v = Number(window.localStorage.getItem(HEIGHT_KEY))
    if (Number.isFinite(v) && v >= MIN_TIMELINE_H) return v
  } catch { /* storage unavailable: use the default */ }
  return 320
}

function storedSnap(): boolean {
  try { return window.localStorage.getItem(SNAP_KEY) !== '0' } catch { return true }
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

export interface TimelineActions {
  split: () => void
  lift: () => void
  ripple: () => void
  link: () => void
  unlink: () => void
  addTrack: (kind: 'video' | 'audio') => void
  removeTrack: (id: string) => void
  setTrack: (id: string, patch: Partial<Record<'hidden' | 'locked' | 'muted' | 'solo', boolean>>) => void
  dropMedia: (mediaId: string, trackId: string | null, timeUs: number) => void
}

interface Drag {
  mode: 'move' | 'start' | 'end'
  id: string
  ids: string[]
  x0: number
  y0: number
  base: Timeline
  moved: boolean
  result: EditResult | null
}

/**
 * The timeline editor (PHASE3_PLAN §2.3, M3): tracks, clips with filmstrips
 * and waveforms, drag to move (also to another track), drag the edges to
 * trim, snapping, a playhead, zoom (Ctrl+wheel around the pointer, + / −,
 * Zoom to Fit) and scrolling (wheel: tracks; Shift+wheel: time). Every edit is
 * a pure command (commands.ts); the panel only previews it while dragging and
 * commits it on release. Zoom and scroll are view preferences of this browser,
 * remembered per sequence, never saved into the sequence.
 */
export function TimelinePanel(props: {
  sequenceId: string
  name: string
  doc: Timeline
  media: Map<string, MediaInfo & { removed?: boolean }>
  prep: Record<string, PrepareStatus>
  durationUs: number
  status: SaveStatus
  revision: number
  message: string | null
  playheadUs: number
  playing: boolean
  onPlayhead: (us: number) => void
  selection: string[]
  onSelect: (ids: string[]) => void
  onCommit: (r: EditResult) => void
  onSave: () => void
  undo: () => void
  redo: () => void
  canUndo: boolean
  canRedo: boolean
  actions: TimelineActions
  /** Analysis findings per media id, drawn on the clips (M4). */
  marks?: Record<string, ClipMark[]>
  /** An Auto Edit plan shown on the timeline (M5): removals shaded on the tracks it cuts. */
  plan?: { shading: PlanShading; highlight?: [number, number] | null } | null
  /** Showing a plan's result: nothing can be edited until the user goes back. */
  readOnly?: boolean
}) {
  const { sequenceId, doc, media, prep, playheadUs, selection, onSelect, onCommit, onPlayhead, actions } = props
  const fps = doc.settings.fps
  const [height, setHeight] = useState(storedHeight)
  const [pps, setPps] = useState(() => loadView(sequenceId)?.pps ?? 40)
  const [snap, setSnap] = useState(storedSnap)
  // M4 analysis marks: hidden unless the user shows them (per sequence, this browser only).
  const [marksOn, setMarksOn] = useState(() => loadMarksVisible(sequenceId))
  const [dragView, setDragView] = useState<{ doc: Timeline | null; error: string | null; snapAt: number | null } | null>(null)
  const [dropAt, setDropAt] = useState<{ track: string; us: number } | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const cornerRef = useRef<HTMLDivElement>(null)
  const pendingScroll = useRef<{ left: number; top: number } | null>(null)
  const resize = useRef<{ y: number; h: number } | null>(null)
  const drag = useRef<Drag | null>(null)
  const ppsRef = useRef(pps)
  useEffect(() => { ppsRef.current = pps })
  const readOnly = !!props.readOnly
  // The visible part of the timeline (virtualisation, M5): updated on scroll and resize.
  const [viewport, setViewport] = useState({ left: 0, w: 1600 })
  const vpFrame = useRef(0)
  const measureViewport = useCallback(() => {
    if (vpFrame.current) return
    vpFrame.current = requestAnimationFrame(() => {
      vpFrame.current = 0
      const el = scrollRef.current
      const w = el ? el.clientWidth - (cornerRef.current?.offsetWidth ?? 176) : 0
      if (el) setViewport((v) => (v.left === el.scrollLeft && v.w === w ? v : { left: el.scrollLeft, w }))
    })
  }, [])
  useEffect(() => {
    const el = scrollRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => measureViewport())
    ro.observe(el)
    return () => ro.disconnect()
  }, [measureViewport])
  useLayoutEffect(() => { measureViewport() })

  // ── per-sequence view (zoom + scroll), restored after the first layout ──
  const [viewSid, setViewSid] = useState(sequenceId)
  if (viewSid !== sequenceId) {
    setViewSid(sequenceId)
    setPps(loadView(sequenceId)?.pps ?? 40)
    setMarksOn(loadMarksVisible(sequenceId))
  }
  useLayoutEffect(() => {                       // restore this sequence's scroll position
    const el = scrollRef.current
    const v = loadView(sequenceId)
    if (el) { el.scrollLeft = v?.scrollLeft ?? 0; el.scrollTop = v?.scrollTop ?? 0 }
  }, [sequenceId])
  useLayoutEffect(() => {                       // apply the scroll a zoom asked for
    const el = scrollRef.current
    if (el && pendingScroll.current) {
      el.scrollLeft = pendingScroll.current.left
      el.scrollTop = pendingScroll.current.top
      pendingScroll.current = null
    }
  })
  const saveTimer = useRef<number | null>(null)
  const persistView = useCallback(() => {
    if (saveTimer.current) window.clearTimeout(saveTimer.current)
    saveTimer.current = window.setTimeout(() => {
      const el = scrollRef.current
      if (el) saveView(sequenceId, { pps: ppsRef.current, scrollLeft: el.scrollLeft, scrollTop: el.scrollTop })
    }, 250)
  }, [sequenceId])
  useEffect(() => { persistView() }, [pps, persistView])

  const headW = () => cornerRef.current?.offsetWidth ?? 176
  // One zoom gesture (a burst of wheel notches, or one button press) keeps
  // the time under the pointer fixed. That time is read once from the real
  // scroll position when the gesture starts; every step of the gesture then
  // places it back under the same x, so rounding can never accumulate.
  const gesture = useRef<{ tUs: number; x: number; until: number } | null>(null)
  const applyZoom = useCallback((factor: number, x: number) => {
    const el = scrollRef.current
    if (!el) return
    const now = performance.now()
    const g = gesture.current
    if (!g || now > g.until || Math.abs(g.x - x) > 2) {
      const scroll = pendingScroll.current?.left ?? el.scrollLeft
      gesture.current = { tUs: ((scroll + x) / ppsRef.current) * 1e6, x, until: now + 300 }
    } else g.until = now + 300
    const { tUs } = gesture.current!
    const next = zoomAt(ppsRef.current, (tUs / 1e6) * ppsRef.current - x, x, factor)
    // At a zoom limit the scale does not change, so React does not re-render
    // and a pending scroll would linger until the next unrelated render (now
    // every scroll, with virtualisation) and snap the view back. Nothing
    // changes at the limit, so nothing is scheduled.
    if (next.pps === ppsRef.current && !pendingScroll.current) return
    ppsRef.current = next.pps
    pendingScroll.current = { left: next.scroll, top: el.scrollTop }
    setPps(next.pps)
  }, [])

  // Wheel: Ctrl/⌘ + wheel zooms around the pointer; Shift + wheel scrolls
  // along the timeline; the plain wheel scrolls the tracks (browser default).
  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault()
        const x = e.clientX - el.getBoundingClientRect().left - headW()
        applyZoom(wheelFactor(e.deltaY), Math.max(0, x))
      } else if (e.shiftKey) {
        e.preventDefault()
        el.scrollLeft += e.deltaY || e.deltaX
      }
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [applyZoom])

  const zoomButton = (factor: number) => {
    const el = scrollRef.current
    if (!el) return
    const viewW = el.clientWidth - headW()
    const px = (playheadUs / 1e6) * ppsRef.current - el.scrollLeft
    applyZoom(factor, px >= 0 && px <= viewW ? px : viewW / 2)
  }
  const zoomFit = () => {
    const el = scrollRef.current
    if (!el) return
    const fit = fitPps(sequenceEnd(doc), el.clientWidth - headW())
    if (fit === ppsRef.current && !pendingScroll.current) { el.scrollLeft = 0; return }   // no re-render: scroll now
    pendingScroll.current = { left: 0, top: el.scrollTop }
    setPps(fit)
  }

  // Follow the playhead while playing.
  useEffect(() => {
    const el = scrollRef.current
    if (!el || !props.playing) return
    const viewW = el.clientWidth - headW()
    const px = (playheadUs / 1e6) * pps - el.scrollLeft
    if (px > viewW - 30 || px < 0) el.scrollLeft = Math.max(0, (playheadUs / 1e6) * pps - viewW * 0.1)
  }, [playheadUs, props.playing, pps])

  // ── panel resize (unchanged from M1) ──
  const persistH = (h: number) => { try { window.localStorage.setItem(HEIGHT_KEY, String(Math.round(h))) } catch { /* ignore */ } }
  const clampH = (h: number) => Math.max(MIN_TIMELINE_H, Math.min(Math.round(window.innerHeight * 0.75), h))
  const onResizeKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
    e.preventDefault()
    const h = clampH(height + (e.key === 'ArrowUp' ? 24 : -24))
    setHeight(h); persistH(h)
  }

  // ── clip dragging (move / trim) ──
  const usToPx = (us: number) => (us / 1e6) * pps
  const onClipDown = (e: PointerEvent<HTMLSpanElement>, it: Item, track: Track) => {
    if (e.button !== 0) return
    e.stopPropagation()
    if (trackPress(true, e.altKey) === 'scrub') {         // Alt: move the playhead, never the clip or the selection
      e.preventDefault()
      e.currentTarget.setPointerCapture(e.pointerId)
      clipScrub.current = true
      onPlayhead(scrubTime(e.clientX))
      return
    }
    const rect = e.currentTarget.getBoundingClientRect()
    const off = e.clientX - rect.left
    const mode: Drag['mode'] = off < EDGE_PX ? 'start' : off > rect.width - EDGE_PX ? 'end' : 'move'
    let ids = selection
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      ids = selection.includes(it.id) ? selection.filter((x) => x !== it.id) : [...selection, it.id]
      onSelect(ids)
      return
    }
    if (!selection.includes(it.id)) { ids = [it.id]; onSelect(ids) }
    if (track.locked || readOnly) return
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { mode, id: it.id, ids: mode === 'move' ? [it.id, ...ids.filter((x) => x !== it.id)] : [it.id],
      x0: e.clientX, y0: e.clientY, base: doc, moved: false, result: null }
  }
  const onClipMove = (e: PointerEvent<HTMLSpanElement>) => {
    if (clipScrub.current) { onPlayhead(scrubTime(e.clientX)); return }
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x0, dy = e.clientY - d.y0
    if (!d.moved && Math.abs(dx) < 3 && Math.abs(dy) < 3) return
    d.moved = true
    let dt = (dx / pps) * 1e6
    const group = withLinked(d.base, d.ids)
    const pts = snap ? snapPoints(d.base, group, playheadUs) : []
    const thr = (SNAP_PX / pps) * 1e6
    let snapAt: number | null = null
    if (d.mode === 'move') {
      const edges: number[] = []
      for (const t of d.base.tracks) if (t.kind !== 'caption') for (const i of t.items as Item[]) if (group.has(i.id)) edges.push(i.start_us + dt, itemEnd(i) + dt)
      const s = snap ? snapDelta(edges, pts, thr) : null
      if (s) { dt += s.delta; snapAt = s.at }
      d.result = moveClips(d.base, d.ids, dt, media, Math.round(dy / TRACK_H))
    } else {
      const it = d.base.tracks.flatMap((t) => (t.kind === 'caption' ? [] : (t.items as Item[]))).find((i) => i.id === d.id)!
      let edge = (d.mode === 'start' ? it.start_us : itemEnd(it)) + dt
      const s = snap ? snapDelta([edge], pts, thr) : null
      if (s) { edge += s.delta; snapAt = s.at }
      d.result = trimClip(d.base, d.id, d.mode, edge, media)
    }
    setDragView((v) => ({ doc: d.result?.ok ? d.result.doc : (v?.doc ?? null), error: d.result && !d.result.ok ? d.result.error : null, snapAt }))
  }
  const onClipUp = () => {
    if (clipScrub.current) { clipScrub.current = false; return }
    const d = drag.current
    drag.current = null
    setDragView(null)
    if (d?.moved && d.result?.ok) onCommit(d.result)
    else if (d && !d.moved && selection.length > 1) onSelect([d.id])
  }

  // ── ruler, empty lanes and Alt over clips: scrub the playhead (a view action: no edit, no revision) ──
  const scrubbing = useRef(false)
  const rulerRef = useRef<HTMLDivElement>(null)
  const clipScrub = useRef(false)
  const laneScrub = useRef<{ x0: number; moved: boolean } | null>(null)
  const timeAt = (clientX: number, el: HTMLElement) => Math.max(0, ((clientX - el.getBoundingClientRect().left) / pps) * 1e6)
  const scrubTime = (clientX: number) => (rulerRef.current ? timeAt(clientX, rulerRef.current) : 0)
  const endLaneScrub = () => {
    const s = laneScrub.current
    laneScrub.current = null
    if (s && !s.moved) onSelect([])                        // a plain click on an empty lane still clears the selection
  }
  // Alt held: clips show the scrub cursor (Alt-drag moves the playhead over a clip).
  const [altHeld, setAltHeld] = useState(false)
  useEffect(() => {
    const on = (e: globalThis.KeyboardEvent) => { if (e.key === 'Alt') setAltHeld(e.type === 'keydown') }
    const off = () => setAltHeld(false)
    window.addEventListener('keydown', on); window.addEventListener('keyup', on); window.addEventListener('blur', off)
    return () => { window.removeEventListener('keydown', on); window.removeEventListener('keyup', on); window.removeEventListener('blur', off) }
  }, [])
  const shown = dragView?.doc ?? doc
  const visibleS = Math.max(60, Math.max(props.durationUs, sequenceEnd(shown)) / 1e6 + 20)
  const width = Math.ceil(visibleS * pps)
  const step = tickStep(pps)
  const win = visibleWindow(Math.max(0, viewport.left), Math.max(1, viewport.w), pps)
  const ticks = visibleTicks(step, win, visibleS)
  const dragging = !!dragView?.doc
  const inView = (items: Item[]) => (dragging ? items.filter((i) => itemEnd(i) > win.t0 && i.start_us < win.t1) : visibleItems(items, win))
  const shade = props.plan?.shading
  const shadeSpans = shade ? shadeGeometry(shade.ranges.filter(([a, b]) => b > win.t0 && a < win.t1), pps) : []
  const linkedSel = withLinked(doc, selection)
  const empty = doc.tracks.every((t) => (t.kind === 'caption' ? t.cues.length === 0 : t.items.length === 0))
  const hasSel = selection.length > 0
  const selLinked = selection.some((id) => doc.tracks.some((t) => t.kind !== 'caption' && (t.items as Item[]).some((i) => i.id === id && i.link)))

  return (
    <section className={`tl-panel${altHeld ? ' alt-scrub' : ''}`} style={{ height }} aria-label="Timeline">
      <div className="tl-resize" role="separator" aria-orientation="horizontal" aria-label="Resize timeline"
        aria-valuenow={height} aria-valuemin={MIN_TIMELINE_H} tabIndex={0}
        onPointerDown={(e) => { resize.current = { y: e.clientY, h: height }; e.currentTarget.setPointerCapture(e.pointerId) }}
        onPointerMove={(e) => { if (resize.current) setHeight(clampH(resize.current.h + (resize.current.y - e.clientY))) }}
        onPointerUp={() => { if (resize.current) { resize.current = null; persistH(height) } }}
        onKeyDown={onResizeKey} />
      <header className="tl-head">
        <div className="tl-title">
          <strong>{props.name}</strong>
          <span className="small muted">{doc.settings.width} × {doc.settings.height} · {fpsLabel(fps)} · {timecode(props.durationUs, fps)}</span>
        </div>
        <div className="tl-tools" role="toolbar" aria-label="Timeline tools">
          <Button size="sm" icon aria-label="Undo" title="Undo (Ctrl+Z). Undo history is kept for this session only; saved versions are in History." disabled={!props.canUndo || readOnly} onClick={props.undo}><Undo2 size={14} /></Button>
          <Button size="sm" icon aria-label="Redo" title="Redo (Ctrl+Shift+Z). Undo history is kept for this session only." disabled={!props.canRedo || readOnly} onClick={props.redo}><Redo2 size={14} /></Button>
          <span className="tl-sep" />
          <Button size="sm" icon aria-label="Split at playhead" title="Split at the playhead (S)" disabled={readOnly} onClick={actions.split}><Scissors size={14} /></Button>
          <Button size="sm" icon aria-label="Delete clip" title="Delete, leave the gap (Delete)" disabled={!hasSel || readOnly} onClick={actions.lift}><Trash2 size={14} /></Button>
          <Button size="sm" aria-label="Ripple delete" title="Delete and close the gap (Shift+Delete)" disabled={!hasSel || readOnly} onClick={actions.ripple}>Ripple</Button>
          {selLinked
            ? <Button size="sm" icon aria-label="Unlink" title="Unlink picture and sound" onClick={actions.unlink}><Unlink2 size={14} /></Button>
            : <Button size="sm" icon aria-label="Link" title="Link one video and one audio clip of the same file" disabled={selection.length !== 2} onClick={actions.link}><Link2 size={14} /></Button>}
          <button type="button" className="tl-tbtn wide" aria-pressed={snap} aria-label="Snapping" title="Snap to clip edges and the playhead"
            onClick={() => { const v = !snap; setSnap(v); try { window.localStorage.setItem(SNAP_KEY, v ? '1' : '0') } catch { /* ignore */ } }}>
            <Magnet size={14} />
          </button>
          <Button size="sm" aria-pressed={marksOn} className={marksOn ? 'tl-marks-on' : undefined}
            title="Analysis findings (black, frozen, shake, silence, scene cuts…) drawn on the clips. A view setting: nothing is saved in the sequence."
            onClick={() => { const v = !marksOn; setMarksOn(v); saveMarksVisible(sequenceId, v) }}>
            <ScanSearch size={14} /> {marksOn ? 'Hide analysis marks' : 'Show analysis marks'}
          </Button>
          <span className="tl-sep" />
          <Button size="sm" icon aria-label="Zoom out" title="Zoom out (Ctrl+wheel)" onClick={() => zoomButton(1 / 1.5)}><Minus size={14} /></Button>
          <Button size="sm" icon aria-label="Zoom in" title="Zoom in (Ctrl+wheel)" onClick={() => zoomButton(1.5)}><Plus size={14} /></Button>
          <Button size="sm" icon aria-label="Zoom to fit" title="Zoom to fit the whole sequence" onClick={zoomFit}><Maximize2 size={14} /></Button>
          <span className="tl-timecode" aria-label="Playhead position">{timecode(playheadUs, fps)}</span>
          <SaveIndicator status={props.status} revision={props.revision} message={props.message} />
          <Button size="sm" onClick={props.onSave} disabled={readOnly || props.status === 'saving' || props.status === 'conflict'} title="Save now and keep this point in the history (Ctrl+S)">
            <Save size={14} /> Save
          </Button>
        </div>
      </header>
      {dragView?.error && <div className="tl-drag-error" role="status">{dragView.error}</div>}
      <div className="tl-scroll" ref={scrollRef} onScroll={() => { persistView(); measureViewport() }}>
        <div className="tl-grid" style={{ width: `calc(${width}px + var(--tl-head-w))`, ['--tl-track-h' as string]: `${TRACK_H}px` }}>
          <div className="tl-corner" ref={cornerRef}>
            <button type="button" className="tl-add" disabled={readOnly} onClick={() => actions.addTrack('video')} title="Add a video track">+ Video</button>
            <button type="button" className="tl-add" disabled={readOnly} onClick={() => actions.addTrack('audio')} title="Add an audio track">+ Audio</button>
          </div>
          <div className="tl-ruler" ref={rulerRef} style={{ width }} role="slider" tabIndex={0} aria-label="Playhead"
            aria-valuemin={0} aria-valuemax={Math.round(visibleS)} aria-valuenow={Math.round(playheadUs / 1e6)}
            aria-valuetext={timecode(playheadUs, fps)}
            onPointerDown={(e) => { scrubbing.current = true; e.currentTarget.setPointerCapture(e.pointerId); onPlayhead(timeAt(e.clientX, e.currentTarget)) }}
            onPointerMove={(e) => { if (scrubbing.current) onPlayhead(timeAt(e.clientX, e.currentTarget)) }}
            onPointerUp={() => { scrubbing.current = false }}
            onKeyDown={(e) => {
              const frame = 1e6 * fps.den / fps.num
              if (e.key === 'ArrowRight') { e.preventDefault(); onPlayhead(playheadUs + frame) }
              if (e.key === 'ArrowLeft') { e.preventDefault(); onPlayhead(Math.max(0, playheadUs - frame)) }
              if (e.key === 'Home') onPlayhead(0)
              if (e.key === 'End') onPlayhead(sequenceEnd(doc))
            }}>
            {ticks.map((s) => (
              <span key={s} className="tl-tick" style={{ left: s * pps }}>{rulerLabel(s, step)}</span>
            ))}
            {shown.markers.filter((m) => m.at_us >= win.t0 && m.at_us < win.t1).map((m) => (
              <span key={m.id} className="tl-marker" style={{ left: usToPx(m.at_us) }} title={m.label || 'Marker'} aria-label={`Marker ${m.label}`} />
            ))}
            {shade?.ticks.filter((k) => k.at >= win.t0 && k.at < win.t1).map((k) => (
              <span key={k.id} className={`tl-plan-tick ${k.kind}`} style={{ left: usToPx(k.at) }} title={`${k.kind === 'marker' ? 'New marker' : 'Split'}: ${k.label}`} />
            ))}
          </div>
          {shown.tracks.map((t) => {
            const kindCount = shown.tracks.filter((x) => x.kind === t.kind).length
            const canRemove = t.kind !== 'caption' && t.items.length === 0 && kindCount > 1
            return (
              <div className="tl-row" key={t.id}>
                <div className={`tl-track-head ${t.kind}`}>
                  <span className="tl-track-name" title={t.name}>{trackIcon(t)} {t.name}</span>
                  <span className="tl-track-btns" inert={readOnly || undefined}>
                    {t.kind === 'audio' ? (
                      <>
                        <button type="button" className="tl-tbtn" aria-pressed={t.muted} aria-label={`Mute ${t.name}`}
                          title={t.muted ? 'Unmute' : 'Mute'} onClick={() => actions.setTrack(t.id, { muted: !t.muted })}>
                          {t.muted ? <VolumeX size={13} /> : <Volume2 size={13} />}
                        </button>
                        <button type="button" className="tl-tbtn solo" aria-pressed={t.solo} aria-label={`Solo ${t.name}`}
                          title="Solo" onClick={() => actions.setTrack(t.id, { solo: !t.solo })}>S</button>
                      </>
                    ) : (
                      <button type="button" className="tl-tbtn" aria-pressed={t.hidden} aria-label={`Hide ${t.name}`}
                        title={t.hidden ? 'Show' : 'Hide'} onClick={() => actions.setTrack(t.id, { hidden: !t.hidden })}>
                        {t.hidden ? <EyeOff size={13} /> : <Eye size={13} />}
                      </button>
                    )}
                    <button type="button" className="tl-tbtn" aria-pressed={t.locked} aria-label={`Lock ${t.name}`}
                      title={t.locked ? 'Unlock' : 'Lock'} onClick={() => actions.setTrack(t.id, { locked: !t.locked })}>
                      {t.locked ? <Lock size={13} /> : <LockOpen size={13} />}
                    </button>
                    {canRemove && (
                      <button type="button" className="tl-tbtn" aria-label={`Remove ${t.name}`} title="Remove this empty track"
                        onClick={() => actions.removeTrack(t.id)}><Trash2 size={12} /></button>
                    )}
                  </span>
                </div>
                <div className={`tl-lane ${t.kind}${(t.kind !== 'audio' && t.hidden) || (t.kind === 'audio' && t.muted) ? ' off' : ''}${t.locked ? ' locked' : ''}`}
                  style={{ width }} data-track={t.id}
                  onPointerDown={(e) => {
                    if (e.button !== 0) return
                    e.currentTarget.setPointerCapture(e.pointerId)
                    laneScrub.current = { x0: e.clientX, moved: false }
                    onPlayhead(timeAt(e.clientX, e.currentTarget))
                  }}
                  onPointerMove={(e) => {
                    const s = laneScrub.current
                    if (s) {
                      if (Math.abs(e.clientX - s.x0) >= CLICK_SLOP_PX) s.moved = true
                      onPlayhead(timeAt(e.clientX, e.currentTarget))
                    } else {                                // hint: the line can be grabbed here
                      const x = e.clientX - e.currentTarget.getBoundingClientRect().left
                      e.currentTarget.style.cursor = nearPlayhead(x, usToPx(playheadUs)) ? 'ew-resize' : ''
                    }
                  }}
                  onPointerUp={endLaneScrub}
                  onPointerCancel={() => { laneScrub.current = null }}
                  onLostPointerCapture={() => { laneScrub.current = null }}
                  onDragOver={(e) => {
                    if (readOnly || t.kind === 'caption' || !e.dataTransfer.types.includes('application/x-aikinz-media')) return
                    e.preventDefault(); e.dataTransfer.dropEffect = 'copy'
                    setDropAt({ track: t.id, us: timeAt(e.clientX, e.currentTarget) })
                  }}
                  onDragLeave={() => setDropAt(null)}
                  onDrop={(e) => {
                    const id = e.dataTransfer.getData('application/x-aikinz-media')
                    setDropAt(null)
                    if (!id || t.kind === 'caption' || readOnly) return
                    e.preventDefault()
                    actions.dropMedia(id, t.id, timeAt(e.clientX, e.currentTarget))
                  }}>
                  {dropAt?.track === t.id && <span className="tl-drop" style={{ left: usToPx(dropAt.us) }} />}
                  {shade?.tracks.has(t.id) && shadeSpans.map((g, i) => (
                    <span key={`cut${i}`} className="tl-plan-cut" style={{ left: g.left, width: g.width }} aria-hidden="true" />
                  ))}
                  {props.plan?.highlight && shade?.tracks.has(t.id) && (
                    <span className="tl-plan-cut hl" style={{ left: usToPx(props.plan.highlight[0]),
                      width: Math.max(2, usToPx(props.plan.highlight[1] - props.plan.highlight[0])) }} aria-hidden="true" />
                  )}
                  {shade?.unaffected.has(t.id) && shade.ranges.length > 0 && (
                    <span className="tl-plan-note small">Not affected by this plan</span>
                  )}
                  {t.kind === 'caption'
                    ? visibleCues(t.cues, win).map((c) => (
                      <span key={c.id} className="tl-cue" style={{ left: usToPx(c.start_us), width: Math.max(4, usToPx(c.end_us - c.start_us)) }}
                        title={c.text}>{c.text}</span>
                    ))
                    : inView(t.items as Item[]).map((it) => {
                      const m = media.get(it.media_id)
                      const len = itemLen(it)
                      const w = Math.max(4, usToPx(len))
                      const st = prep[it.media_id]
                      const sel = selection.includes(it.id), lsel = !sel && linkedSel.has(it.id)
                      const muted = 'muted' in it && it.muted
                      return (
                        <span key={it.id} className={`tl-clip ${t.kind}${m?.removed ? ' missing' : ''}${sel ? ' selected' : ''}${lsel ? ' linked-sel' : ''}${t.locked ? ' locked' : ''}`}
                          style={{ left: usToPx(it.start_us), width: w }} data-clip={it.id} role="button" tabIndex={-1}
                          aria-pressed={sel} aria-label={`${m?.filename ?? 'Missing media'} at ${timecode(it.start_us, fps)}`}
                          title={`${m?.filename ?? 'Missing media'} · ${timecode(len, fps)}${it.speed !== 1 ? ` · ${it.speed}×` : ''}`}
                          onPointerDown={(e) => onClipDown(e, it, t)} onPointerMove={onClipMove} onPointerUp={onClipUp}
                          onPointerCancel={onClipUp}>
                          {t.kind === 'video' && st?.derivatives.filmstrip && (
                            <ClipFilmstrip info={st.derivatives.filmstrip} inUs={it.in_us} speed={it.speed} width={w} height={TRACK_H - 12} pps={pps}
                              visibleFrom={(win.t0 / 1e6) * pps - usToPx(it.start_us)} visibleTo={(win.t1 / 1e6) * pps - usToPx(it.start_us)} />
                          )}
                          {t.kind === 'audio' && st?.derivatives.waveform && (
                            <ClipWaveform info={st.derivatives.waveform} inUs={it.in_us} outUs={it.out_us} width={w} height={TRACK_H - 12} />
                          )}
                          {marksOn && (props.marks?.[it.media_id] ?? []).map((mk, i) => {
                            if (mk.on !== 'both' && mk.on !== t.kind) return null
                            const g = markGeometry(mk, it, pps, w)
                            return g && <span key={i} className={`clip-mark sev-${mk.severity}${mk.point ? ' point' : ''}`}
                              style={{ left: g.left, width: g.width }} title={mk.title} aria-hidden="true" />
                          })}
                          <span className="clip-label">
                            {m?.removed && <AlertTriangle size={12} />}{it.link && <Link2 size={10} />}{muted && <VolumeX size={11} />}
                            {' '}{m?.filename ?? 'Missing media'}{it.speed !== 1 ? ` · ${it.speed}×` : ''}
                          </span>
                          <span className="clip-edge l" aria-hidden="true" /><span className="clip-edge r" aria-hidden="true" />
                        </span>
                      )
                    })}
                </div>
              </div>
            )
          })}
          {dragView?.snapAt != null && <div className="tl-snapline" style={{ left: `calc(var(--tl-head-w) + ${usToPx(dragView.snapAt)}px)` }} aria-hidden="true" />}
          <div className="tl-playhead" style={{ left: `calc(var(--tl-head-w) + ${usToPx(playheadUs)}px)` }} aria-hidden="true">
            {/* Grab the playhead by its knob in the ruler and drag it, like scrubbing the ruler. Only the knob
                takes the pointer: the line over the tracks never blocks drops, moves or trims. The ruler stays
                the keyboard control (role="slider"). */}
            <span className="tl-playhead-grip" title="Drag to move the playhead"
              onPointerDown={(e) => {
                if (e.button !== 0) return
                e.stopPropagation(); e.preventDefault()
                scrubbing.current = true; e.currentTarget.setPointerCapture(e.pointerId)
              }}
              onPointerMove={(e) => { if (scrubbing.current && rulerRef.current) onPlayhead(timeAt(e.clientX, rulerRef.current)) }}
              onPointerUp={() => { scrubbing.current = false }}
              onPointerCancel={() => { scrubbing.current = false }}>
              <span className="tl-playhead-knob" />
            </span>
          </div>
        </div>
        {empty && (
          <p className="tl-empty small muted">
            Drag a file here from the media bin, or select a file and use “Add to timeline” in the Inspector.
          </p>
        )}
      </div>
    </section>
  )
}
