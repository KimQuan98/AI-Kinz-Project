import {
  AlertTriangle, Captions, Check, CloudOff, Eye, EyeOff, Headphones, Keyboard, Link2, Loader2, Lock, LockOpen, Magnet, Maximize2, Minus,
  Music, Plus, Redo2, Save, ScanSearch, Scissors, Trash2, Undo2, Unlink2, Video, Volume2, VolumeX,
} from 'lucide-react'
import { useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent,
  type RefObject } from 'react'
import { Button } from '../../components/ui'
import type { AudioItem, PrepareStatus, Timeline, Track } from '../../types/video'
import * as loops from './loops'
import { ClipFilmstrip, ClipWaveform } from './ClipVisuals'
import {
  type EditResult, type Item, type MediaInfo, boxSelect, insertSummary, itemEnd, itemLen, moveOrInsertClips, sameTimeline, sequenceEnd, snapDelta, snapPoints, trimClip,
  withLinked,
} from './commands'
import { clipName, cueGroupName, cueName, rovingStops } from './a11y'
import { shortcutHint as hint } from './keymap'
import { fpsLabel, rulerLabel, tickStep, timecode } from './time'
import type { SaveStatus } from './useSequence'
import { clampPps, fitPps, loadView, saveView, wheelFactor, zoomAt } from './zoom'
import { type ClipMark, markGeometry } from './analysisMarks'
import { loadMarksVisible, saveMarksVisible } from './analysisControls'
import { CLICK_SLOP_PX, nearPlayhead, trackPress } from './playheadDrag'
import { type PlanShading, shadeGeometry } from './planOverlay'
import { layoutCues, visibleItems, visibleTicks, visibleWindow } from './virtual'
import { dragCue } from './captionCommands'
import { EDGE_PX, edgeZonePx } from './dragZones'
import { captionWarnings } from './captionRules'

const HEIGHT_KEY = 'aikinz.video.timelineHeight'
const SNAP_KEY = 'aikinz.video.snap'
const TRACK_H = 52
const HEAD_H = 44
const RULER_H = 26
// EDGE_PX (trim handle width) and edgeZonePx: ./dragZones
// Caption resize handles (S2 UX follow-up): inside a cue's edges when the cue is at least
// CUE_INSIDE_MIN_PX wide (as the old edge zones). A narrower cue shows them as two tabs hanging
// below its body, in the lane's empty bottom strip (start tab left of the cue's middle, end tab
// right of it). No handle ever covers a caption body, so a press on any body moves that caption,
// and both edges of a narrow cue stay reachable at any zoom (S2 UX review). Where each caption box
// sits, and which captions are drawn as one group at low zoom, comes from layoutCues (S2 UX review 2).
const CUE_HANDLE_PX = 8
const CUE_INSIDE_MIN_PX = 3 * EDGE_PX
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

export function SaveIndicator({ status, revision, message, name }: { status: SaveStatus; revision: number; message: string | null; name?: string }) {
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
      {/* Read with the status, not shown: which sequence was saved (K8). The visible label is unchanged. */}
      {status === 'saved' && name ? <span className="sr-only"> of “{name}”</span> : null}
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

/** What the page's keyboard handler can ask the timeline to do (M6 S1). */
export interface TimelineHandle {
  /** Zoom one step in (+1) or out (−1) around the playhead. */
  zoom: (dir: 1 | -1) => void
  /** Scroll a clip or caption into view and give it keyboard focus. */
  focusItem: (id: string) => void
}

/** Box selection in progress: times and track rows of the two corners. */
interface Box { t0: number; t1: number; r0: number; r1: number; add: boolean; base: string[]; x0: number; y0: number; moved: boolean }
const AUTO_SCROLL_PX = 36

interface Drag {
  mode: 'move' | 'start' | 'end'
  id: string
  ids: string[]
  x0: number
  y0: number
  base: Timeline
  moved: boolean
  result: EditResult | null
  /** Why this clip cannot be dragged at all (locked track, read-only preview): said once the pointer moves. */
  blocked?: string
}


/** Ghost of the dragged clip where the pointer puts it, while that position is refused. */
interface Ghost { left: number; width: number; row: number }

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
  /** Opens the keyboard shortcut guide (the same dialog as the ? key). */
  onHelp: () => void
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
  /** The track shown in the Track inspector (M6). */
  selectedTrack?: string | null
  onSelectTrack?: (id: string | null) => void
  /** Double-click on a caption: edit it in the Captions tab. */
  onOpenCue?: (id: string) => void
  handleRef?: RefObject<TimelineHandle | null>
}) {
  const { sequenceId, doc, media, prep, playheadUs, selection, onSelect, onCommit, onPlayhead, actions } = props
  const fps = doc.settings.fps
  const [height, setHeight] = useState(storedHeight)
  const [pps, setPps] = useState(() => loadView(sequenceId)?.pps ?? 40)
  const [snap, setSnap] = useState(storedSnap)
  // M4 analysis marks: hidden unless the user shows them (per sequence, this browser only).
  const [marksOn, setMarksOn] = useState(() => loadMarksVisible(sequenceId))
  // `cue`: the caption being dragged, drawn on its own until the drop (layoutCues `pinned`).
  const [dragView, setDragView] = useState<{ doc: Timeline | null; error: string | null; snapAt: number | null; cue?: string
    info?: string | null; insertAt?: number | null; ghost?: Ghost | null } | null>(null)
  // The outcome of the last clip drag that was refused (or inserted), kept after the pointer is released
  // until it is dismissed or the next drag starts.
  const [notice, setNotice] = useState<{ kind: 'error' | 'info'; text: string } | null>(null)
  const [dropAt, setDropAt] = useState<{ track: string; us: number } | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const cornerRef = useRef<HTMLDivElement>(null)
  const pendingScroll = useRef<{ left: number; top: number } | null>(null)
  const resize = useRef<{ y: number; h: number } | null>(null)
  const drag = useRef<Drag | null>(null)
  const ppsRef = useRef(pps)
  useEffect(() => { ppsRef.current = pps })
  const readOnly = !!props.readOnly
  // Roving focus (M6): one tab stop per track, the clip last focused there.
  const [remembered, setRemembered] = useState<Record<string, string>>({})
  const pendingFocus = useRef<string | null>(null)
  const [box, setBox] = useState<Box | null>(null)
  const boxRef = useRef<Box | null>(null)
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
  // M8 S3 (Q15): one user-timing mark, `tl:clips-drawn`, the first time this sequence's clips are in
  // the DOM, for the performance harness (P1, open time). It changes nothing on screen.
  const drawnFor = useRef<string | null>(null)
  useLayoutEffect(() => {
    if (drawnFor.current === sequenceId || !scrollRef.current?.querySelector('.tl-clip')) return
    drawnFor.current = sequenceId
    performance.clearMarks('tl:clips-drawn')
    performance.mark('tl:clips-drawn', { detail: { sequenceId } })
  })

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
  /** Pressing a caption group (S2 UX review 2): zoom in so the group's span fills half the view, centred, and at
   *  least ×2, so repeated presses always split it (at MAX_PPS a 0.2 s caption is 80 px). A view action only. */
  const zoomToSpan = (startUs: number, endUs: number) => {
    const el = scrollRef.current
    if (!el) return
    const viewW = el.clientWidth - headW()
    const next = clampPps(Math.max(ppsRef.current * 2, (viewW * 0.5) / Math.max(0.2, (endUs - startUs) / 1e6)))
    if (next === ppsRef.current) return
    ppsRef.current = next
    pendingScroll.current = { left: Math.max(0, ((startUs + endUs) / 2e6) * next - viewW / 2), top: el.scrollTop }
    setPps(next)
  }

  // Follow the playhead while playing.
  useEffect(() => {
    const el = scrollRef.current
    if (!el || !props.playing) return
    const viewW = el.clientWidth - headW()
    const px = (playheadUs / 1e6) * pps - el.scrollLeft
    if (px > viewW - 30 || px < 0) el.scrollLeft = Math.max(0, (playheadUs / 1e6) * pps - viewW * 0.1)
  }, [playheadUs, props.playing, pps])

  // ── keyboard: zoom around the playhead, move focus to a clip (M6) ──
  const scrollToTime = useCallback((startUs: number, endUs: number) => {
    const el = scrollRef.current
    if (!el) return
    const viewW = el.clientWidth - headW()
    const a = (startUs / 1e6) * ppsRef.current, b = (endUs / 1e6) * ppsRef.current
    if (a >= el.scrollLeft && b <= el.scrollLeft + viewW) return            // already fully in view
    // Show its start; if it fits, scroll only as far as needed to show its end too.
    const fits = b - a <= viewW - 48
    el.scrollLeft = Math.max(0, fits && a > el.scrollLeft ? b - viewW + 24 : a - 24)
  }, [])
  const latestDoc = useRef(doc)
  useEffect(() => { latestDoc.current = doc })
  const [focusTick, setFocusTick] = useState(0)
  useImperativeHandle(props.handleRef, () => ({
      zoom: (dir: 1 | -1) => zoomButton(dir > 0 ? 1.5 : 1 / 1.5),
      focusItem: (id: string) => {
        const d = latestDoc.current
        for (const t of d.tracks) {
          const hit = t.kind === 'caption' ? t.cues.find((c) => c.id === id) : (t.items as Item[]).find((i) => i.id === id)
          if (!hit) continue
          scrollToTime(hit.start_us, 'end_us' in hit ? hit.end_us : itemEnd(hit))
          setRemembered((r) => ({ ...r, [t.id]: id }))
          pendingFocus.current = id
          setFocusTick((n) => n + 1)
          return
        }
      },
  }))
  useLayoutEffect(() => {
    const id = pendingFocus.current
    if (!id) return
    // A caption drawn inside a group at this zoom: focus the group (S2 UX review 2).
    const el = scrollRef.current?.querySelector<HTMLElement>(`[data-clip="${id}"], [data-cue="${id}"]`)
      ?? scrollRef.current?.querySelector<HTMLElement>(`[data-cue-cluster~="${id}"]`)
    if (!el) return
    pendingFocus.current = null
    el.focus({ preventScroll: true })
    el.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  })
  void focusTick

  // ── box selection: Shift+drag on an empty lane (Ctrl+Shift adds) ──
  const rowOf = (clientY: number) => {
    const g = scrollRef.current?.querySelector<HTMLElement>('.tl-grid')
    if (!g) return 0
    const y = clientY - g.getBoundingClientRect().top - RULER_H
    return Math.max(0, Math.min(latestDoc.current.tracks.length - 1, Math.floor(y / TRACK_H)))
  }
  const boxIds = (b: Box) => {
    const d = latestDoc.current
    const [r0, r1] = [Math.min(b.r0, b.r1), Math.max(b.r0, b.r1)]
    const hits = boxSelect(d, b.t0, b.t1, d.tracks.slice(r0, r1 + 1).map((t) => t.id))
    return b.add ? [...new Set([...b.base, ...hits])] : hits
  }
  const autoScroll = useRef<number | null>(null)
  const lastPointer = useRef({ x: 0, y: 0 })
  const updateBox = (clientX: number, clientY: number) => {
    const b = boxRef.current
    const ruler = rulerRef.current
    if (!b || !ruler) return
    lastPointer.current = { x: clientX, y: clientY }
    if (Math.abs(clientX - b.x0) >= CLICK_SLOP_PX || Math.abs(clientY - b.y0) >= CLICK_SLOP_PX) b.moved = true
    if (!b.moved) return
    b.t1 = timeAt(clientX, ruler)
    b.r1 = rowOf(clientY)
    setBox({ ...b })
    onSelect(boxIds(b))
  }
  const stopAutoScroll = () => { if (autoScroll.current) { window.clearInterval(autoScroll.current); autoScroll.current = null } }
  const endBox = (cancel: boolean) => {
    const b = boxRef.current
    boxRef.current = null
    setBox(null)
    stopAutoScroll()
    if (b && cancel) onSelect(b.base)
  }
  useEffect(() => {
    if (!box) return
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); endBox(true) } }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  })
  useEffect(() => stopAutoScroll, [])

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
    const edge = edgeZonePx(rect.width)
    const mode: Drag['mode'] = off < edge ? 'start' : off > rect.width - edge ? 'end' : 'move'
    let ids = selection
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      ids = selection.includes(it.id) ? selection.filter((x) => x !== it.id) : [...selection, it.id]
      onSelect(ids)
      return
    }
    if (!selection.includes(it.id)) { ids = [it.id]; onSelect(ids) }
    const blocked = readOnly ? 'This is a preview of an Auto Edit plan: clips cannot be moved here. Go back to the sequence to edit it.'
      : track.locked ? `“${track.name}” is locked: its clips cannot be moved or trimmed. Unlock the track first.` : undefined
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { mode, id: it.id, ids: mode === 'move' ? [it.id, ...ids.filter((x) => x !== it.id)] : [it.id],
      x0: e.clientX, y0: e.clientY, base: doc, moved: false, result: null, blocked }
    // Followed on the window, not the clip: the clip's element is replaced when it changes track, which
    // ends its pointer capture, and the release must still finish the drag.
    stopDragListen.current?.()
    const move = (ev: globalThis.PointerEvent) => dragFns.current.move(ev.clientX, ev.clientY)
    const up = (ev: globalThis.PointerEvent) => { stopDragListen.current?.(); dragFns.current.end(ev.type === 'pointercancel') }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
    stopDragListen.current = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up)
      stopDragListen.current = null
    }
  }
  const onClipMove = (e: PointerEvent<HTMLSpanElement>) => {
    if (clipScrub.current) onPlayhead(scrubTime(e.clientX))
  }
  const dragMove = (clientX: number, clientY: number) => {
    const d = drag.current
    if (!d) return
    const dx = clientX - d.x0, dy = clientY - d.y0
    if (!d.moved && Math.abs(dx) < 3 && Math.abs(dy) < 3) return
    if (!d.moved) setNotice(d.blocked ? { kind: 'error', text: d.blocked } : null)
    d.moved = true
    if (d.blocked) return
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
      const shift = Math.round(dy / TRACK_H)
      d.result = moveOrInsertClips(d.base, d.ids, dt, media, shift)
      if (d.result.ok) {
        const ins = d.result.insert
        setDragView({ doc: d.result.doc, error: null, snapAt: ins ? null : snapAt, info: ins ? insertSummary(ins) : null,
          insertAt: ins ? ins.atUs : null, ghost: null })
      } else {
        // Refused here: show the sequence as it is, the clip's outline where the pointer puts it, and why.
        const f = d.base.tracks.findIndex((t) => t.kind !== 'caption' && (t.items as Item[]).some((i) => i.id === d.id))
        const src = d.base.tracks[f]!
        const same = d.base.tracks.map((t, i) => [t, i] as const).filter(([t]) => t.kind === src.kind)
        const k = same.findIndex(([, i]) => i === f)
        const row = same[Math.max(0, Math.min(same.length - 1, k + shift))]![1]
        const it = (src.kind === 'caption' ? [] : (src.items as Item[])).find((i) => i.id === d.id)!
        setDragView({ doc: null, error: d.result.error, snapAt, info: null, insertAt: null,
          ghost: { left: usToPx(Math.max(0, it.start_us + dt)), width: Math.max(4, usToPx(itemLen(it))), row } })
      }
      return
    } else {
      const it = d.base.tracks.flatMap((t) => (t.kind === 'caption' ? [] : (t.items as Item[]))).find((i) => i.id === d.id)!
      let edge = (d.mode === 'start' ? it.start_us : itemEnd(it)) + dt
      const s = snap ? snapDelta([edge], pts, thr) : null
      if (s) { edge += s.delta; snapAt = s.at }
      d.result = trimClip(d.base, d.id, d.mode, edge, media)
    }
    setDragView((v) => ({ doc: d.result?.ok ? d.result.doc : (v?.doc ?? null), error: d.result && !d.result.ok ? d.result.error : null, snapAt }))
  }
  // ── caption dragging (M6 S2): body moves, edges trim; neighbours clamp, so cues never overlap ──
  const cueDrag = useRef<{ id: string; mode: 'move' | 'start' | 'end'; x0: number; base: Timeline; moved: boolean; result: EditResult | null } | null>(null)
  const onCueDown = (e: PointerEvent<HTMLSpanElement>, id: string, sel: boolean, locked: boolean, edge: 'move' | 'start' | 'end' = 'move') => {
    if (e.button !== 0) return
    e.stopPropagation()
    if (trackPress(true, e.altKey) === 'scrub') {
      e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); clipScrub.current = true; onPlayhead(scrubTime(e.clientX)); return
    }
    if (e.shiftKey || e.ctrlKey || e.metaKey) { onSelect(sel ? selection.filter((x) => x !== id) : [...selection, id]); return }
    if (!sel || selection.length > 1) onSelect([id])
    if (locked || readOnly) return
    // The body always moves the cue; its start and end handles (separate elements) trim it.
    if (edge !== 'move') {
      // A pointer press on a handle focuses the cue, as a press on its body does, so the editor's
      // keys (Delete, nudge, …) keep working after the drag; keyboard users reach the handle with Tab.
      e.preventDefault()
      e.currentTarget.parentElement?.querySelector<HTMLElement>('[data-cue]')?.focus({ preventScroll: true })
    }
    e.currentTarget.setPointerCapture(e.pointerId)
    cueDrag.current = { id, mode: edge, x0: e.clientX, base: doc, moved: false, result: null }
  }
  const onCueMove = (e: PointerEvent<HTMLSpanElement>) => {
    if (clipScrub.current) { onPlayhead(scrubTime(e.clientX)); return }
    const d = cueDrag.current
    if (!d) return
    const dx = e.clientX - d.x0
    if (!d.moved && Math.abs(dx) < 3) return
    d.moved = true
    let dt = (dx / pps) * 1e6
    let snapAt: number | null = null
    const cue = d.base.tracks.flatMap((t) => (t.kind === 'caption' ? t.cues : [])).find((c) => c.id === d.id)!
    if (snap) {
      const pts = snapPoints(d.base, new Set(), playheadUs).filter((p) => p !== cue.start_us && p !== cue.end_us)
      const edges = d.mode === 'move' ? [cue.start_us + dt, cue.end_us + dt] : [(d.mode === 'start' ? cue.start_us : cue.end_us) + dt]
      const sd = snapDelta(edges, pts, (SNAP_PX / pps) * 1e6)
      if (sd) { dt += sd.delta; snapAt = sd.at }
    }
    d.result = dragCue(d.base, d.id, d.mode, dt)
    setDragView((v) => ({ doc: d.result?.ok ? d.result.doc : (v?.doc ?? null), error: d.result && !d.result.ok ? d.result.error : null, snapAt,
      cue: d.id }))
  }
  /** A focused resize handle: ←/→ move that edge one frame, Shift+←/→ one second (the same rules as dragging). */
  const onCueHandleKey = (e: KeyboardEvent<HTMLSpanElement>, id: string, edge: 'start' | 'end') => {
    const dir = e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -1 : e.key === 'ArrowRight' || e.key === 'ArrowUp' ? 1 : 0
    if (!dir || e.ctrlKey || e.metaKey || e.altKey) return
    e.preventDefault()
    e.stopPropagation()
    const step = e.shiftKey ? 1e6 : (1e6 * fps.den) / fps.num
    const r = dragCue(doc, id, edge, dir * step)
    if (r.ok && r.doc !== doc) onCommit(r)
  }
  const onCueUp = () => {
    if (clipScrub.current) { clipScrub.current = false; return }
    const d = cueDrag.current
    cueDrag.current = null
    setDragView(null)
    if (d?.moved && d.result?.ok && d.result.doc !== d.base) onCommit(d.result)
  }

  const onClipUp = () => {
    if (clipScrub.current) clipScrub.current = false
  }
  /** The pointer was released (or the drag cancelled): commit the previewed edit, or say why nothing changed. */
  const dragEnd = (cancelled: boolean) => {
    const d = drag.current
    drag.current = null
    setDragView(null)
    if (!d) return
    if (!d.moved) { if (selection.length > 1) onSelect([d.id]); return }
    if (d.blocked) return                                   // already said when the drag started
    if (cancelled) return
    if (d.result?.ok) {
      // Released where it started (dragged away and back): no edit, so no revision, autosave or undo step.
      if (sameTimeline(d.result.doc, d.base)) { setNotice(null); return }
      onCommit(d.result)
      setNotice(d.result.insert ? { kind: 'info', text: `${insertSummary(d.result.insert)} Undo with ${hint('undo')}.` } : null)
    } else if (d.result) {
      setNotice({ kind: 'error', text: `${d.mode === 'move' ? 'Not moved.' : 'Not trimmed.'} ${d.result.error}` })
    }
  }
  const dragFns = useRef({ move: dragMove, end: dragEnd })
  useEffect(() => { dragFns.current = { move: dragMove, end: dragEnd } })
  const stopDragListen = useRef<(() => void) | null>(null)
  useEffect(() => () => stopDragListen.current?.(), [])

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
  const stops = rovingStops(doc, remembered)
  const pinnedCue = dragView?.doc ? (dragView.cue ?? null) : null
  const cueLayouts = useMemo(() => new Map(shown.tracks.flatMap((t) => (t.kind === 'caption' ? [[t.id, layoutCues(t.cues, pps, pinnedCue)] as const] : []))),
    [shown, pps, pinnedCue])
  // A caption group: a press (or Enter/Space when focused) zooms in on it; Alt+drag over it moves the playhead.
  const onGroupDown = (e: PointerEvent<HTMLSpanElement>) => {
    if (e.button !== 0) return
    e.stopPropagation()                                   // not a lane press: no playhead jump, no box selection
    if (trackPress(true, e.altKey) === 'scrub') {
      e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); clipScrub.current = true; onPlayhead(scrubTime(e.clientX))
    }
  }
  const openGroup = (ids: string[], startUs: number, endUs: number, focusFirst: boolean) => {
    zoomToSpan(startUs, endUs)
    if (focusFirst) { pendingFocus.current = ids[0]!; setFocusTick((n) => n + 1) }
  }
  const visibleS = Math.max(60, Math.max(props.durationUs, sequenceEnd(shown)) / 1e6 + 20)
  const width = Math.ceil(visibleS * pps)
  const step = tickStep(pps)
  const win = visibleWindow(Math.max(0, viewport.left), Math.max(1, viewport.w), pps)
  const ticks = visibleTicks(step, win, visibleS)
  const dragging = !!dragView?.doc
  // The roving tab stop of each track is always rendered, so Tab can reach every track.
  const inView = (items: Item[]) => {
    const vis = dragging ? items.filter((i) => itemEnd(i) > win.t0 && i.start_us < win.t1) : visibleItems(items, win)
    const extra = items.filter((i) => stops.has(i.id) && !vis.includes(i))
    return extra.length ? [...vis, ...extra] : vis
  }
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
          <Button size="sm" icon aria-label="Undo" title={`Undo (${hint('undo')}). Undo history is kept for this session only; saved versions are in History.`} disabled={!props.canUndo || readOnly} onClick={props.undo}><Undo2 size={14} /></Button>
          <Button size="sm" icon aria-label="Redo" title={`Redo (${hint('redo')}). Undo history is kept for this session only.`} disabled={!props.canRedo || readOnly} onClick={props.redo}><Redo2 size={14} /></Button>
          <span className="tl-sep" />
          <Button size="sm" icon aria-label="Split at playhead" title={`Split at the playhead (${hint('split')})`} disabled={readOnly} onClick={actions.split}><Scissors size={14} /></Button>
          <Button size="sm" icon aria-label="Delete clip" title={`Delete, leave the gap (${hint('lift')})`} disabled={!hasSel || readOnly} onClick={actions.lift}><Trash2 size={14} /></Button>
          <Button size="sm" aria-label="Ripple delete" title={`Delete and close the gap (${hint('ripple')})`} disabled={!hasSel || readOnly} onClick={actions.ripple}>Ripple</Button>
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
          <Button size="sm" icon aria-label="Zoom out" title={`Zoom out (${hint('zoomOut')}, or Ctrl+mouse wheel)`} onClick={() => zoomButton(1 / 1.5)}><Minus size={14} /></Button>
          <Button size="sm" icon aria-label="Zoom in" title={`Zoom in (${hint('zoomIn')}, or Ctrl+mouse wheel)`} onClick={() => zoomButton(1.5)}><Plus size={14} /></Button>
          <Button size="sm" icon aria-label="Zoom to fit" title="Zoom to fit the whole sequence" onClick={zoomFit}><Maximize2 size={14} /></Button>
          <span className="tl-timecode" aria-label="Playhead position">{timecode(playheadUs, fps)}</span>
          <SaveIndicator status={props.status} revision={props.revision} message={props.message} name={props.name} />
          <Button size="sm" onClick={props.onSave} disabled={readOnly || props.status === 'saving' || props.status === 'conflict'} title={`Save now and keep this point in the history (${hint('save')})`}>
            <Save size={14} /> Save
          </Button>
          <Button size="sm" className="tl-help-btn" onClick={props.onHelp}
            title={`Keyboard shortcuts (${hint('help')}): every key and mouse gesture of the editor and what it does`}>
            <Keyboard size={14} aria-hidden="true" /> Keyboard shortcuts ({hint('help')})
          </Button>
        </div>
      </header>
      {dragView?.error || dragView?.info
        ? <div className={`tl-drag-status${dragView.error ? ' error' : ' info'}`} role="status" data-testid="tl-drag-status">{dragView.error ?? dragView.info}</div>
        : notice && (
          <div className={`tl-drag-status persistent ${notice.kind}`} role={notice.kind === 'error' ? 'alert' : 'status'} data-testid="tl-edit-notice">
            <span>{notice.text}</span>
            <button type="button" className="tl-notice-close" aria-label="Dismiss" title="Dismiss" onClick={() => setNotice(null)}>×</button>
          </div>
        )}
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
            data-global-keys="true">
            {ticks.map((s) => (
              <span key={s} className="tl-tick" style={{ left: s * pps }}>{rulerLabel(s, step)}</span>
            ))}
            {shown.markers.filter((m) => m.at_us >= win.t0 && m.at_us < win.t1).map((m) => (
              <span key={m.id} className="tl-marker" style={{ left: usToPx(m.at_us) }} title={m.label || 'Marker'} aria-label={`Marker ${m.label}`} />
            ))}
            {shade?.ticks.filter((k) => k.at >= win.t0 && k.at < win.t1).map((k) => (
              <span key={k.id} className={`tl-plan-tick ${k.kind}`} style={{ left: usToPx(k.at) }} title={`${k.kind === 'marker' ? 'New marker' : 'Split'}: ${k.label}`} />
            ))}
            <span className="tl-ruler-playhead" style={{ left: usToPx(playheadUs) }} aria-hidden="true">
              {/* Grab the playhead by its knob in the ruler and drag it, like scrubbing the ruler. Only the knob
                  takes the pointer: the line over the tracks never blocks drops, moves or trims. The ruler stays
                  the keyboard control (role="slider"). */}
              <span className="tl-playhead-grip" title="Drag to move the playhead"
                onPointerDown={(e) => {
                  if (e.button !== 0) return
                  e.stopPropagation(); e.preventDefault()
                  scrubbing.current = true; e.currentTarget.setPointerCapture(e.pointerId)
                }}
                onPointerMove={(e) => { e.stopPropagation(); if (scrubbing.current && rulerRef.current) onPlayhead(timeAt(e.clientX, rulerRef.current)) }}
                onPointerUp={(e) => { e.stopPropagation(); scrubbing.current = false }}
                onPointerCancel={() => { scrubbing.current = false }}>
                <span className="tl-playhead-knob" />
              </span>
            </span>
          </div>
          {shown.tracks.map((t) => {
            const kindCount = shown.tracks.filter((x) => x.kind === t.kind).length
            const canRemove = (t.kind === 'caption' ? t.cues.length === 0 : t.items.length === 0) && kindCount > 1
            return (
              <div className="tl-row" key={t.id}>
                <div className={`tl-track-head ${t.kind}${props.selectedTrack === t.id ? ' current' : ''}`} role="group"
                  aria-label={`${t.name}, ${t.kind} track${t.locked ? ', locked' : ''}`}>
                  <button type="button" className="tl-track-name" title={`${t.name}: track settings`}
                    aria-label={`Track settings: ${t.name}`} aria-pressed={props.selectedTrack === t.id}
                    onClick={() => props.onSelectTrack?.(props.selectedTrack === t.id ? null : t.id)}>
                    {trackIcon(t)} <span className="tl-track-label">{t.name}</span>
                  </button>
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
                    if (e.shiftKey) {                        // box selection; the playhead stays where it is
                      const t0 = timeAt(e.clientX, e.currentTarget), r = rowOf(e.clientY)
                      boxRef.current = { t0, t1: t0, r0: r, r1: r, add: e.ctrlKey || e.metaKey, base: selection,
                        x0: e.clientX, y0: e.clientY, moved: false }
                      const sc = scrollRef.current
                      autoScroll.current = window.setInterval(() => {
                        if (!sc || !boxRef.current?.moved) return
                        const r2 = sc.getBoundingClientRect(), { x, y } = lastPointer.current
                        const dx = x > r2.right - AUTO_SCROLL_PX ? 24 : x < r2.left + headW() + AUTO_SCROLL_PX ? -24 : 0
                        const dy = y > r2.bottom - AUTO_SCROLL_PX ? 16 : y < r2.top + RULER_H + AUTO_SCROLL_PX ? -16 : 0
                        if (dx || dy) { sc.scrollLeft += dx; sc.scrollTop += dy; updateBox(x, y) }
                      }, 50)
                      return
                    }
                    laneScrub.current = { x0: e.clientX, moved: false }
                    onPlayhead(timeAt(e.clientX, e.currentTarget))
                  }}
                  onPointerMove={(e) => {
                    if (boxRef.current) { updateBox(e.clientX, e.clientY); return }
                    const s = laneScrub.current
                    if (s) {
                      if (Math.abs(e.clientX - s.x0) >= CLICK_SLOP_PX) s.moved = true
                      onPlayhead(timeAt(e.clientX, e.currentTarget))
                    } else {                                // hint: the line can be grabbed here
                      const x = e.clientX - e.currentTarget.getBoundingClientRect().left
                      e.currentTarget.style.cursor = nearPlayhead(x, usToPx(playheadUs)) ? 'ew-resize' : ''
                    }
                  }}
                  onPointerUp={() => { if (boxRef.current) endBox(false); else endLaneScrub() }}
                  onPointerCancel={() => { laneScrub.current = null; if (boxRef.current) endBox(true) }}
                  onLostPointerCapture={() => { laneScrub.current = null; if (boxRef.current) endBox(false) }}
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
                    ? (cueLayouts.get(t.id) ?? []).filter((b) => (b.endUs > win.t0 && b.cues[0]!.start_us < win.t1)
                        || b.cues.some((c) => stops.has(c.id))).map((b) => {
                      if (b.cues.length > 1) {
                        // Captions too close together to tell apart at this zoom: one group box (S2 UX review 2).
                        const ids = b.cues.map((c) => c.id), selIds = ids.filter((id) => selection.includes(id))
                        const s0 = b.cues[0]!.start_us
                        return (
                          <span key={`group:${ids[0]}`} className={`tl-cue-cluster${selIds.length ? ' selected' : ''}`} role="button"
                            data-cue-cluster={ids.join(' ')} data-selected={selIds.join(' ')}
                            tabIndex={ids.some((id) => stops.has(id)) ? 0 : -1}
                            aria-label={cueGroupName({ count: ids.length, track: t, start: s0, end: b.endUs, fps, selected: selIds.length })}
                            title={`${ids.length} captions, too close together to show one by one at this zoom. Click to zoom in.`}
                            style={{ left: b.left, width: b.width }}
                            onFocus={() => setRemembered((r) => (ids.includes(r[t.id] ?? '') ? r : { ...r, [t.id]: ids[0]! }))}
                            onPointerDown={onGroupDown} onPointerMove={onCueMove} onPointerUp={onCueUp} onPointerCancel={onCueUp}
                            onClick={(e) => { if (!e.altKey) openGroup(ids, s0, b.endUs, false) }}
                            onKeyDown={(e) => {
                              if ((e.key === 'Enter' || e.key === ' ') && !e.ctrlKey && !e.metaKey && !e.altKey) {
                                e.preventDefault(); e.stopPropagation(); openGroup(ids, s0, b.endUs, true)
                              }
                            }}>{b.width >= 18 ? ids.length : null}</span>
                        )
                      }
                      const c = b.cues[0]!
                      const sel = selection.includes(c.id)
                      const warn = captionWarnings(c.text, c.start_us, c.end_us, t.style, t.language, null)
                      const wPx = usToPx(c.end_us - c.start_us)
                      const inside = wPx >= CUE_INSIDE_MIN_PX
                      const editable = !t.locked && !readOnly
                      const short = c.text.length > 40 ? `${c.text.slice(0, 40)}…` : c.text
                      return (
                        <span key={c.id} className={`tl-cue-wrap${sel ? ' selected' : ''}${inside ? '' : ' narrow'}`} data-cue-wrap={c.id}
                          style={{ left: b.left, width: b.width }}>
                          <span className={`tl-cue${sel ? ' selected' : ''}${warn.length ? ' warn' : ''}${t.locked ? ' locked' : ''}`} data-cue={c.id} role="button"
                            tabIndex={stops.has(c.id) ? 0 : -1} aria-pressed={sel}
                            aria-label={cueName({ text: c.text, track: t, start: c.start_us, end: c.end_us, fps, selected: sel })}
                            title={warn.length ? [c.text, '', ...warn.map((w) => `⚠ ${w.message}`)].join(String.fromCharCode(10)) : c.text}
                            onFocus={() => setRemembered((r) => (r[t.id] === c.id ? r : { ...r, [t.id]: c.id }))}
                            onPointerDown={(e) => onCueDown(e, c.id, sel, t.locked)} onPointerMove={onCueMove}
                            onPointerUp={onCueUp} onPointerCancel={onCueUp}
                            onDoubleClick={(e) => { if (!e.altKey && props.onOpenCue) { e.preventDefault(); props.onOpenCue(c.id) } }}>{c.text}</span>
                          {editable && (['start', 'end'] as const).map((edge) => {
                            const at = edge === 'start' ? c.start_us : c.end_us
                            return (
                              <span key={edge} className={`cue-handle ${edge === 'start' ? 'l' : 'r'}`} data-cue-handle={edge} role="slider"
                                tabIndex={sel && stops.has(c.id) ? 0 : -1}
                                aria-label={`${edge === 'start' ? 'Start' : 'End'} of caption “${short}”`}
                                aria-valuemin={0} aria-valuemax={14400} aria-valuenow={Math.round(at / 1000) / 1000}
                                aria-valuetext={`${timecode(at, fps)}. Left and Right arrows: one frame; with Shift: one second`}
                                aria-orientation="horizontal"
                                style={{ width: CUE_HANDLE_PX }}
                                onKeyDown={(e) => onCueHandleKey(e, c.id, edge)}
                                onPointerDown={(e) => onCueDown(e, c.id, sel, t.locked, edge)} onPointerMove={onCueMove}
                                onPointerUp={onCueUp} onPointerCancel={onCueUp} />
                            )
                          })}
                        </span>
                      )
                    })
                    : inView(t.items as Item[]).map((it) => {
                      const m = media.get(it.media_id)
                      const len = itemLen(it)
                      const w = Math.max(4, usToPx(len))
                      const st = prep[it.media_id]
                      const sel = selection.includes(it.id), lsel = !sel && linkedSel.has(it.id)
                      const muted = 'muted' in it && it.muted
                      return (
                        <span key={it.id} className={`tl-clip ${t.kind}${m?.removed ? ' missing' : ''}${sel ? ' selected' : ''}${lsel ? ' linked-sel' : ''}${t.locked ? ' locked' : ''}`}
                          style={{ left: usToPx(it.start_us), width: w }} data-clip={it.id} role="button" tabIndex={stops.has(it.id) ? 0 : -1}
                          aria-pressed={sel} aria-label={clipName({ filename: m?.filename, track: t, start: it.start_us, end: itemEnd(it), fps,
                            linked: !!it.link, selected: sel, muted: !!muted, locked: t.locked, speed: it.speed })}
                          onFocus={() => setRemembered((r) => (r[t.id] === it.id ? r : { ...r, [t.id]: it.id }))}
                          title={`${m?.filename ?? 'Missing media'} · ${timecode(len, fps)}${it.speed !== 1 ? ` · ${it.speed}×` : ''}`}
                          onPointerDown={(e) => onClipDown(e, it, t)} onPointerMove={onClipMove} onPointerUp={onClipUp}
                          onPointerCancel={onClipUp}>
                          {t.kind === 'video' && st?.derivatives.filmstrip && (
                            <ClipFilmstrip info={st.derivatives.filmstrip} inUs={it.in_us} speed={it.speed} width={w} height={TRACK_H - 12} pps={pps}
                              visibleFrom={(win.t0 / 1e6) * pps - usToPx(it.start_us)} visibleTo={(win.t1 / 1e6) * pps - usToPx(it.start_us)} />
                          )}
                          {t.kind === 'audio' && st?.derivatives.waveform && !('loop' in it && it.loop) && (
                            <ClipWaveform info={st.derivatives.waveform} inUs={it.in_us} outUs={it.out_us} width={w} height={TRACK_H - 12} />
                          )}
                          {t.kind === 'audio' && 'loop' in it && it.loop && (
                            // A looped clip (M6 S3): one waveform per pass in view, and a marker where each pass begins.
                            loops.loopSegments(it as AudioItem, Math.max(it.start_us, win.t0), Math.min(itemEnd(it), win.t1), doc.settings.sample_rate)
                              .slice(0, 400).map((sg) => (
                                <span key={sg.start_n} className="loop-seg" style={{ left: usToPx(sg.start_us - it.start_us), width: Math.max(1, usToPx(sg.end_us - sg.start_us)) }}>
                                  {st?.derivatives.waveform && (
                                    <ClipWaveform info={st.derivatives.waveform} inUs={sg.src_us} outUs={sg.src_us + (sg.end_us - sg.start_us)}
                                      width={Math.max(1, usToPx(sg.end_us - sg.start_us))} height={TRACK_H - 12} />
                                  )}
                                  {sg.pass_start && <span className="loop-mark" aria-hidden="true" data-loop-boundary={sg.start_us} />}
                                </span>
                              ))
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
                            {'loop' in it && it.loop ? ` · loops ×${loops.playsTimes(it as AudioItem, doc.settings.sample_rate).toFixed(1)}` : ''}
                          </span>
                          <span className="clip-edge l" aria-hidden="true" style={{ width: edgeZonePx(w) }} />
                          <span className="clip-edge r" aria-hidden="true" style={{ width: edgeZonePx(w) }} />
                        </span>
                      )
                    })}
                </div>
              </div>
            )
          })}
          {box?.moved && (
            <div className="tl-box" aria-hidden="true" style={{
              left: `calc(var(--tl-head-w) + ${usToPx(Math.min(box.t0, box.t1))}px)`, width: Math.max(1, usToPx(Math.abs(box.t1 - box.t0))),
              top: RULER_H + Math.min(box.r0, box.r1) * TRACK_H, height: (Math.abs(box.r1 - box.r0) + 1) * TRACK_H }} />
          )}
          {dragView?.insertAt != null && <div className="tl-insertline" data-testid="tl-insert-line" style={{ left: `calc(var(--tl-head-w) + ${usToPx(dragView.insertAt)}px)` }} aria-hidden="true" />}
          {dragView?.ghost && <div className="tl-ghost" data-testid="tl-drag-ghost" aria-hidden="true"
            style={{ left: `calc(var(--tl-head-w) + ${dragView.ghost.left}px)`, width: dragView.ghost.width, top: RULER_H + dragView.ghost.row * TRACK_H + 6, height: TRACK_H - 12 }} />}
          {dragView?.snapAt != null && <div className="tl-snapline" style={{ left: `calc(var(--tl-head-w) + ${usToPx(dragView.snapAt)}px)` }} aria-hidden="true" />}
          {/* The playhead line over the tracks (click-through). Its top part and the knob are drawn in the
              sticky ruler, so they stay visible when the tracks are scrolled down. */}
          <div className="tl-playhead" style={{ left: `calc(var(--tl-head-w) + ${usToPx(playheadUs)}px)` }} aria-hidden="true" />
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
