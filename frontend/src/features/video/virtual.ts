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

/** Where a cue is drawn, in px from the lane's start (S2 UX review):
 *  - both edges sit on whole pixels (each within half a pixel of the true time), so two touching
 *    cues share one exact boundary and every pixel column belongs to one cue only (with fractional
 *    edges the browser gave the shared column to whichever cue came later in the page);
 *  - a cue narrower than `floorPx` is drawn that wide only into free space: never past the next
 *    cue's start, so it never covers a neighbour's body. `nextStartUs` is Infinity if none follows. */
export function cueDrawBox(startUs: number, endUs: number, nextStartUs: number, pps: number, floorPx: number): { left: number; width: number } {
  const px = (us: number) => Math.round((us / 1e6) * pps)
  const left = px(startUs)
  const room = nextStartUs === Infinity ? floorPx : px(nextStartUs) - left
  return { left, width: Math.max(px(endUs) - left, Math.min(floorPx, room)) }
}

/** For each cue, the start of the first cue that begins at or after its end (Infinity if none). */
export function nextCueStarts<T extends { id: string; start_us: number; end_us: number }>(cues: readonly T[]): Map<string, number> {
  const starts = cues.map((c) => c.start_us).sort((a, b) => a - b)
  const out = new Map<string, number>()
  for (const c of cues) {
    let lo = 0, hi = starts.length
    while (lo < hi) { const mid = (lo + hi) >> 1; if (starts[mid]! < c.end_us) lo = mid + 1; else hi = mid }
    out.set(c.id, lo < starts.length ? starts[lo]! : Infinity)
  }
  return out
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
