// M8 S3 owner-approved Quick preview corrections (PHASE3_M8_PLAN.md §4.0): pure rules
// behind the picture elements. The browser regression is tests/e2e/m8_s3_quick_preview.py.
import { describe, expect, it } from 'vitest'
import type { VideoItem } from '../../types/video'
import { sourceTime } from './playback'
import { LOOKAHEAD_US, PICTURE_TOLERANCE_S, type Slot, decide, nextCut, pictureNeedsSeek } from './twoPlayer'

const S = 1_000_000
const A = 'a'.repeat(32), B = 'b'.repeat(32)
const FILE = (m: string) => `/api/v2/media/${m}/file`
const PROXY = (m: string) => `/api/v2/media/${m}/derivatives/proxy`

function vitem(id: string, media: string, start: number, inS: number, outS: number): VideoItem {
  return { id, media_id: media, link: null, start_us: start * S, in_us: inS * S, out_us: outS * S, speed: 1, effects: [],
    transition_in: null, fit: 'contain', transform: { scale: 1, x: 0, y: 0, rotate: 0 }, crop: { l: 0, t: 0, r: 0, b: 0 },
    opacity: 1 } as VideoItem
}
const empty: Slot = { itemId: null, mediaId: null, ready: false, src: null }

describe('S3-F1: a paused picture is not seeked to where it already is', () => {
  it('does not seek a paused element whose time already matches the playhead', () => {
    expect(pictureNeedsSeek(5, 5, false)).toBe(false)
    expect(pictureNeedsSeek(7.649241, 7.649241, false)).toBe(false)
    expect(pictureNeedsSeek(5.0004, 5, false)).toBe(false)              // within 1 ms
  })
  it('still makes the initial seek and follows a moved playhead while paused', () => {
    expect(pictureNeedsSeek(0, 5, false)).toBe(true)                    // a freshly loaded element
    expect(pictureNeedsSeek(5, 5 + 1 / 30, false)).toBe(true)           // one frame at 30 fps
    expect(pictureNeedsSeek(5, 5 + 1 / 240, false)).toBe(true)          // one frame at 240 fps
    expect(pictureNeedsSeek(5, 4.99, false)).toBe(true)
  })
  it('leaves the playing rule unchanged: re-seek only past the drift tolerance', () => {
    expect(PICTURE_TOLERANCE_S).toBe(0.3)
    expect(pictureNeedsSeek(5, 5.2, true)).toBe(false)
    expect(pictureNeedsSeek(5, 5.31, true)).toBe(true)
    expect(pictureNeedsSeek(5, 5, true)).toBe(false)
  })
})

describe('S3-F2: a slot whose source URL changed is reloaded, also for the same clip', () => {
  const c1 = vitem('c_1', A, 0, 3, 13)
  const proxied = (m: string) => PROXY(m)
  it('loads the clip from the new URL into the idle element and holds the old frame meanwhile', () => {
    const slots: [Slot, Slot] = [{ itemId: 'c_1', mediaId: A, ready: true, src: FILE(A) }, empty]
    const r = decide(slots, 0, c1, null, 2 * S, LOOKAHEAD_US, proxied)
    expect(r.load).toEqual({ slot: 1, item: c1, sourceS: sourceTime(c1, 2 * S) })
    expect(r.load?.sourceS).toBe(5)
    expect(r).toMatchObject({ active: 0, visible: 0, late: true, swapped: false })
  })
  it('does not load it again while the new element seeks, then swaps to it', () => {
    const seeking: [Slot, Slot] = [{ itemId: 'c_1', mediaId: A, ready: true, src: FILE(A) },
      { itemId: 'c_1', mediaId: A, ready: false, src: PROXY(A) }]
    expect(decide(seeking, 0, c1, null, 2 * S, LOOKAHEAD_US, proxied)).toMatchObject({ load: null, visible: 0, late: true })
    const ready: [Slot, Slot] = [seeking[0], { ...seeking[1], ready: true }]
    expect(decide(ready, 0, c1, null, 2 * S, LOOKAHEAD_US, proxied))
      .toMatchObject({ active: 1, visible: 1, load: null, late: false, swapped: true })
  })
  it('the same when the active element is B', () => {
    const slots: [Slot, Slot] = [empty, { itemId: 'c_1', mediaId: A, ready: true, src: FILE(A) }]
    expect(decide(slots, 1, c1, null, 2 * S, LOOKAHEAD_US, proxied)).toMatchObject({ visible: 1, late: true, load: { slot: 0 } })
  })
  it('changes nothing when the source is already the current one (proxy available from the start)', () => {
    const slots: [Slot, Slot] = [{ itemId: 'c_1', mediaId: A, ready: true, src: PROXY(A) }, empty]
    expect(decide(slots, 0, c1, null, 2 * S, LOOKAHEAD_US, proxied))
      .toEqual({ active: 0, visible: 0, load: null, late: false, swapped: false, preroll: null })
  })
  it('reloads a pre-loaded next clip whose source changed', () => {
    const c2 = vitem('c_2', B, 10, 0, 10)
    const d = { tracks: [{ id: 't_v1', kind: 'video', hidden: false, items: [vitem('c_1', A, 0, 0, 10), c2] }] } as never
    const cur = vitem('c_1', A, 0, 0, 10)
    const slots: [Slot, Slot] = [{ itemId: 'c_1', mediaId: A, ready: true, src: PROXY(A) },
      { itemId: 'c_2', mediaId: B, ready: true, src: FILE(B) }]
    const r = decide(slots, 0, cur, nextCut(d, 9 * S), 9 * S, LOOKAHEAD_US, proxied)
    expect(r.load).toMatchObject({ slot: 1, item: c2 })
    expect(r.preroll).toBeNull()                                       // the stale element is not started
  })
})
