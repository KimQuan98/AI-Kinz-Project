// Caption preview over Quick Preview (PHASE3_M6_PLAN.md §4.3); the geometry is in overlayGeometry.ts.
// The faces the visible captions use are loaded on demand (captionFonts.ts);
// until they are, the overlay says the preview is not yet accurate.
// A selected caption can be dragged to another place in the frame (owner request before S5): the drag is
// shown live, kept inside the frame, and committed once on release as the cue's position (fractions of
// the frame, so it is the same at every preview size and in the rendered file). Escape cancels it.
import { type PointerEvent, useEffect, useRef, useState } from 'react'
import { styleOf } from './captionCommands'
import { type CaptionFontState, facesFor, useCaptionFaces } from './captionFonts'
import { clampCaptionPos, overlayGeometry, overlayRuns, overlayStyles, visibleCaptions } from './overlayGeometry'
import type { CuePos, Timeline, TrackPos } from '../../types/video'

interface CueDrag { id: string; x0: number; y0: number; start: CuePos; w: number; h: number; fw: number; fh: number; moved: boolean }

export function CaptionOverlay({ doc, playheadUs, frameH, fonts, selection = [], onMoveCue }: {
  doc: Timeline; playheadUs: number; frameH: number; fonts: CaptionFontState
  /** Selected ids: a selected, visible caption on an unlocked track can be dragged. */
  selection?: string[]
  /** Commit a caption's new place; absent (read-only views): captions cannot be dragged. */
  onMoveCue?: (cueId: string, pos: CuePos) => void
}) {
  const shown = visibleCaptions(doc, playheadUs)
  const faces = useCaptionFaces(fonts, facesFor(shown, fonts.coverage))   // keyed by face, so a new array each render is fine
  const layer = useRef<HTMLDivElement>(null)
  const drag = useRef<CueDrag | null>(null)
  const [live, setLive] = useState<{ id: string; pos: CuePos } | null>(null)
  useEffect(() => {
    if (!live) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || !drag.current) return
      e.preventDefault(); e.stopPropagation()
      drag.current = null; setLive(null)
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [live])
  if (!frameH) return null

  const down = (e: PointerEvent<HTMLDivElement>, id: string) => {
    if (e.button !== 0 || !layer.current) return
    const text = e.currentTarget.querySelector<HTMLElement>('.qp-caption-text')
    if (!text) return
    e.preventDefault(); e.stopPropagation()
    const f = layer.current.getBoundingClientRect(), r = text.getBoundingClientRect()
    // Start from where the caption is drawn now (its style's place, or its stored position).
    const start = clampCaptionPos({ x: (r.left + r.width / 2 - f.left) / f.width, y: (r.top + r.height / 2 - f.top) / f.height },
      r.width, r.height, f.width, f.height)
    drag.current = { id, x0: e.clientX, y0: e.clientY, start, w: r.width, h: r.height, fw: f.width, fh: f.height, moved: false }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d) return
    const dx = e.clientX - d.x0, dy = e.clientY - d.y0
    if (!d.moved && Math.abs(dx) < 3 && Math.abs(dy) < 3) return
    d.moved = true
    setLive({ id: d.id, pos: clampCaptionPos({ x: d.start.x + dx / d.fw, y: d.start.y + dy / d.fh }, d.w, d.h, d.fw, d.fh) })
  }
  const up = (e: PointerEvent<HTMLDivElement>, cancelled = false) => {
    const d = drag.current
    drag.current = null
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    if (d?.moved && !cancelled && onMoveCue) {
      const dx = e.clientX - d.x0, dy = e.clientY - d.y0
      onMoveCue(d.id, clampCaptionPos({ x: d.start.x + dx / d.fw, y: d.start.y + dy / d.fh }, d.w, d.h, d.fw, d.fh))
    }
    setLive(null)
  }

  return (
    <div className="qp-captions" ref={layer} data-testid="caption-overlay" aria-hidden="true" data-fonts={shown.length ? faces.status : 'idle'}>
      {shown.map(({ track, text, id, pos, own }) => {
        const st = styleOf(track)
        const g = overlayGeometry(st, frameH, doc.settings.width, doc.settings.height)
        const at = live?.id === id ? live.pos : pos
        const { block, text: css } = overlayStyles(st, g, at)
        const movable = !!onMoveCue && !track.locked && selection.includes(id)
        return (
          <div key={track.id} className={`qp-caption${movable ? ' qp-caption-movable' : ''}${live?.id === id ? ' dragging' : ''}`}
            style={movable ? { ...block, pointerEvents: 'auto' } : block} data-cue-overlay={id} data-font={st.font}
            data-pos={at ? `${at.x.toFixed(4)},${at.y.toFixed(4)}` : 'style'}
            data-anchor={at ? String((at as TrackPos).anchor ?? 5) : 'style'}
            data-pos-source={live?.id === id || own ? 'cue' : pos ? 'track' : 'style'}
            title={movable ? 'Drag to move this caption in the frame' : undefined}
            onPointerDown={movable ? (e) => down(e, id) : undefined} onPointerMove={movable ? move : undefined}
            onPointerUp={movable ? (e) => up(e) : undefined} onPointerCancel={movable ? (e) => up(e, true) : undefined}>
            <span className="qp-caption-text" style={css}>{overlayRuns(text, st, fonts.coverage, g).map((r, i) => (
              <span key={i} style={{ fontFamily: r.fontFamily, fontSize: r.fontSize }}>{r.text}</span>))}</span>
          </div>
        )
      })}
      {shown.length > 0 && faces.status === 'loading' && <span className="qp-caption-warn small">Loading caption font…</span>}
      {shown.length > 0 && faces.status === 'failed' && (
        <span className="qp-caption-warn small" data-testid="caption-font-failed">Caption font did not load ({faces.failed.join(', ')}): the preview uses a fallback and is not accurate</span>)}
      {shown.length > 0 && fonts.status === 'failed' && <span className="qp-caption-warn small">Caption fonts could not be read: the preview uses a fallback</span>}
    </div>
  )
}
