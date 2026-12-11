// Gap-free Quick Preview at cuts (PHASE3_M5_PLAN §6.2). Pure and unit-tested.
// Two picture elements, A and B: exactly one is visible at a time. The idle
// one is loaded and seeked (paused) about 1.5 s before the next picture
// change; at the cut it becomes visible and plays. A cut within the SAME
// media also uses the idle element, so the active one is never re-seeked
// mid-play. If the idle element is not ready at the cut, the active one keeps
// its last frame until it is ("late swap"). Audio is not handled here: it
// stays on the Web Audio graph, and the picture elements are always muted.
import type { Timeline, VideoItem } from '../../types/video'
import { itemEnd } from './commands'
import { pictureAt, sourceTime } from './playback'

export const LOOKAHEAD_US = 1_500_000
/** The idle element is loaded this far BEFORE the cut point and started
 *  (hidden, muted) this far ahead of the cut, so it is already presenting
 *  frames when it is swapped in: play() takes a few frames to start. */
export const PREROLL_US = 200_000

export interface Cut { at: number; item: VideoItem | null }

/** While playing, the shown picture is re-seeked only when it drifts more than this from the clock. */
export const PICTURE_TOLERANCE_S = 0.3
/** While paused, the shown picture is seeked when it is further than this from the playhead's source time
 *  (well under one frame at 240 fps). Re-seeking an element that is already there restarts the seek, and
 *  its seeked event draws the paused frame again: an endless loop (M8 S3-F1). */
export const PAUSED_SEEK_EPS_S = 0.001

/** Whether the shown picture element must be seeked to `wantS` (source seconds) at this moment. */
export function pictureNeedsSeek(currentS: number, wantS: number, playing: boolean): boolean {
  return Math.abs(currentS - wantS) > (playing ? PICTURE_TOLERANCE_S : PAUSED_SEEK_EPS_S)
}

/** The next time after t at which the picture changes clip (or ends). */
export function nextCut(doc: Timeline, t: number): Cut | null {
  const now = pictureAt(doc, t)?.item.id ?? null
  const edges = new Set<number>()
  for (const tr of doc.tracks) {
    if (tr.kind !== 'video' || tr.hidden) continue
    for (const it of tr.items) {
      if (it.start_us > t) edges.add(it.start_us)
      if (itemEnd(it) > t) edges.add(itemEnd(it))
    }
  }
  for (const at of [...edges].sort((a, b) => a - b)) {
    const next = pictureAt(doc, at)?.item ?? null
    if ((next?.id ?? null) !== now) return { at, item: next }
  }
  return null
}

/** One picture element: the clip it holds, from which source URL, and whether its seek has completed. */
export interface Slot { itemId: string | null; mediaId: string | null; ready: boolean; src?: string | null }

export interface Decision {
  active: 0 | 1                     // the element that shows (or will show) the current clip
  visible: 0 | 1 | null             // the ONE element shown now (null: no video picture)
  load: { slot: 0 | 1; item: VideoItem; sourceS: number } | null    // load+seek, paused
  late: boolean                     // the current clip is not ready yet: the last frame is held
  swapped: boolean
  preroll: 0 | 1 | null             // start this (hidden, ready) element now: the cut is within PREROLL_US
}

/** Where the idle element waits: PREROLL before the cut point (never before 0). */
export function prerollSource(item: VideoItem, at: number): number {
  return Math.max(0, sourceTime(item, at) - (PREROLL_US / 1e6) * item.speed)
}

/** One step of the A/B rule. `cur` is the clip under the playhead (null for
 *  no picture or a still image), `next` the coming cut. With `srcOf` (the
 *  source URL a media item plays from now), an element holds a clip only when
 *  it was loaded from that URL: when the preview copy arrives after a clip was
 *  loaded from the original file, the clip is loaded again from the new URL
 *  into the idle element while the old one keeps its frame, then swapped in,
 *  as at a cut (M8 S3-F2). */
export function decide(slots: readonly [Slot, Slot], active: 0 | 1, cur: VideoItem | null, next: Cut | null,
  t: number, lookahead = LOOKAHEAD_US, srcOf?: (mediaId: string) => string): Decision {
  const idle: 0 | 1 = active === 0 ? 1 : 0
  const holds = (i: 0 | 1, it: VideoItem) => slots[i].itemId === it.id && (!srcOf || slots[i].src === srcOf(it.media_id))
  if (!cur) {
    const pre = next?.item && next.at - t <= lookahead && !holds(idle, next.item)
      ? { slot: idle, item: next.item, sourceS: prerollSource(next.item, next.at) } : null
    return { active, visible: null, load: pre, late: false, swapped: false, preroll: null }
  }
  if (holds(active, cur)) {
    const pre = next?.item && next.at - t <= lookahead && !holds(idle, next.item)
      ? { slot: idle, item: next.item, sourceS: prerollSource(next.item, next.at) } : null
    const roll = next?.item && next.at - t <= PREROLL_US && holds(idle, next.item) && slots[idle].ready
      ? idle : null
    return { active, visible: active, load: pre, late: false, swapped: false, preroll: roll }
  }
  if (holds(idle, cur)) {
    if (slots[idle].ready) return { active: idle, visible: idle, load: null, late: false, swapped: true, preroll: null }
    return { active, visible: slots[active].itemId ? active : null, load: null, late: true, swapped: false, preroll: null }
  }
  // Neither element holds it (a seek, or a cut closer than the look-ahead): load it into the idle one.
  return { active, visible: slots[active].itemId ? active : null,
    load: { slot: idle, item: cur, sourceS: sourceTime(cur, t) }, late: true, swapped: false, preroll: null }
}

/** CSS object-position x (0–100 %) that shows a static `transform.x` offset
 *  (fraction of the output width, positive = right) for a cover-fit picture
 *  of vw × vh in a box of bw × bh. */
export function objectPositionX(x: number, vw: number, vh: number, bw: number, bh: number): number {
  if (!vw || !vh || !bw || !bh) return 50
  const s = Math.max(bw / vw, bh / vh)
  const excess = (vw * s - bw) / bw                   // in output widths
  if (excess <= 1e-9) return 50
  return Math.max(0, Math.min(100, (0.5 - x / excess) * 100))
}
