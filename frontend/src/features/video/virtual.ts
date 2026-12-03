// Horizontal timeline virtualisation (PHASE3_M5_PLAN §6.1). Pure and
// unit-tested: only what overlaps the visible time range plus one viewport of
// overscan on each side is rendered; the scroll extent stays the whole sequence.
import { itemEnd } from './commands'

export interface TimeWindow { t0: number; t1: number }        // µs, half-open [t0, t1)

/** The rendered window: the viewport plus one viewport of overscan each side. */
export function visibleWindow(scrollLeft: number, viewW: number, pps: number): TimeWindow {
  const w = Math.max(1, viewW)
  return {
    t0: Math.max(0, ((scrollLeft - w) / pps) * 1e6),
    t1: ((scrollLeft + 2 * w) / pps) * 1e6,
  }
}

/** Items overlapping the window. A track's items never overlap and are
 *  sorted by start, so their ends are sorted too: binary search for the first
 *  one ending after t0, then walk until one starts at or after t1. */
export function visibleItems<T extends { start_us: number; in_us: number; out_us: number; speed: number }>(
  items: readonly T[], w: TimeWindow): T[] {
  let lo = 0, hi = items.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (itemEnd(items[mid]!) <= w.t0) lo = mid + 1
    else hi = mid
  }
  const out: T[] = []
  for (let i = lo; i < items.length && items[i]!.start_us < w.t1; i++) out.push(items[i]!)
  return out
}

export function visibleCues<T extends { start_us: number; end_us: number }>(cues: readonly T[], w: TimeWindow): T[] {
  return cues.filter((c) => c.end_us > w.t0 && c.start_us < w.t1)
}

/** The smallest caption body: its two 1 px borders. No caption box is ever narrower. */
export const CUE_MIN_PX = 2
/** A caption narrower than this is widened to it, but only into free space after it. */
export const CUE_FLOOR_PX = 4

/** One drawn caption box: a single caption, or a group of captions too close together to tell apart at this zoom. */
export interface CueBox<T> { cues: T[]; left: number; width: number; endUs: number }

/** How a caption track is drawn at `pps` (S2 UX review 2). Pure and deterministic; boxes in time order.
 *  - Edges sit on whole pixels (each within half a pixel of its time), so touching captions share one exact boundary.
 *  - Every box is at least CUE_MIN_PX wide, and no two boxes overlap, so every caption can be seen and pressed and
 *    no caption's body (or its handles, which stay inside or below it) covers another's.
 *  - A caption narrower than CUE_FLOOR_PX is widened into free space after it, up to CUE_FLOOR_PX.
 *  - Still under CUE_MIN_PX (boxed in by the next caption): it takes up to CUE_MIN_PX from the start of the next
 *    caption, if that one stays at least CUE_MIN_PX wide. Edges move by at most CUE_FLOOR_PX from their true place.
 *  - Otherwise the next caption joins it in one group box, and so on until the group is CUE_MIN_PX wide. A group is
 *    pressed to zoom in on it; its captions are never moved or changed by the layout.
 *  `pinned` (the caption being dragged) is never grouped: it is drawn on its own, at least CUE_MIN_PX wide, in its
 *  place in time order, so the element that holds the pointer capture is never removed or moved in the page during
 *  the drag (moving it would release the capture). Stored times are never changed. */
export function layoutCues<T extends { id: string; start_us: number; end_us: number }>(cues: readonly T[], pps: number,
  pinned: string | null = null): CueBox<T>[] {
  const px = (us: number) => Math.round((us / 1e6) * pps)
  const list = cues.filter((c) => c.id !== pinned).sort((a, b) => a.start_us - b.start_us || a.end_us - b.end_us)
  const out: (CueBox<T> & { open: boolean })[] = []
  const settle = (b: CueBox<T> & { open: boolean }, k: number) => {           // k: index of the caption after b
    const nx = list[k]
    const nextLeft = nx ? px(nx.start_us) : Infinity
    let right = b.left + b.width
    if (right - b.left < CUE_FLOOR_PX) right = Math.max(right, Math.min(b.left + CUE_FLOOR_PX, nextLeft))
    if (right - b.left < CUE_MIN_PX && nx && px(nx.end_us) - (b.left + CUE_MIN_PX) >= CUE_MIN_PX) right = b.left + CUE_MIN_PX
    b.width = right - b.left
    b.open = b.width < CUE_MIN_PX
  }
  list.forEach((c, i) => {
    const prev = out.at(-1)
    const r = px(c.end_us)
    if (prev?.open) {                                                             // too narrow on its own: c joins it
      prev.cues.push(c)
      prev.endUs = Math.max(prev.endUs, c.end_us)
      prev.width = Math.max(prev.left + prev.width, r) - prev.left
      settle(prev, i + 1)
      return
    }
    const left = Math.max(px(c.start_us), prev ? prev.left + prev.width : -Infinity)   // after a borrow, c starts later
    const b = { cues: [c], left, width: Math.max(0, r - left), endUs: c.end_us, open: false }
    out.push(b)
    settle(b, i + 1)
  })
  const boxes: CueBox<T>[] = out.map(({ open: _open, ...b }) => b)
  const p = pinned ? cues.find((c) => c.id === pinned) : undefined
  if (p) {
    const at = boxes.findIndex((b) => b.cues[0]!.start_us > p.start_us)
    boxes.splice(at < 0 ? boxes.length : at, 0,
      { cues: [p], left: px(p.start_us), width: Math.max(CUE_MIN_PX, px(p.end_us) - px(p.start_us)), endUs: p.end_us })
  }
  return boxes
}

export function visibleTicks(step: number, w: TimeWindow, maxS: number): number[] {
  const out: number[] = []
  const first = Math.max(0, Math.floor(w.t0 / 1e6 / step) * step)
  for (let s = first; s <= Math.min(maxS, w.t1 / 1e6); s += step) out.push(s)
  return out
}

/** Filmstrip tile indices for the VISIBLE slice [x0, x1) of a clip that is
 *  `width` px wide (x in px from the clip's left edge). At most `cap` tiles
 *  (the existing 80-tile cap now bounds the visible tiles, so a long clip is
 *  tiled wherever it is seen instead of going blank after 80 tiles). */
export function filmstripTiles(width: number, tileW: number, x0: number, x1: number, cap = 80): number[] {
  const a = Math.max(0, Math.min(width, x0)), b = Math.max(0, Math.min(width, x1))
  if (b <= a || tileW <= 0) return []
  const first = Math.floor(a / tileW)
  const last = Math.min(Math.ceil(width / tileW), Math.ceil(b / tileW))
  const out: number[] = []
  for (let k = first; k < last && out.length < cap; k++) out.push(k)
  return out
}
