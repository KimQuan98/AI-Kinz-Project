// M5 pure helpers: virtualisation window maths, filmstrip tiles on the
// visible slice, the two-player scheduler (one visible picture element at a
// time), static portrait framing, and plan shading/totals.
import { describe, expect, it } from 'vitest'
import type { CutPlan, Timeline, VideoItem, VideoTrack } from '../../types/video'
import { planShading, planTotals, shadeGeometry } from './planOverlay'
import { type Slot, decide, nextCut, objectPositionX } from './twoPlayer'
import { filmstripTiles, visibleCues, visibleItems, visibleTicks, visibleWindow } from './virtual'

const S = 1_000_000
const A = 'a'.repeat(32), B = 'b'.repeat(32)

function vitem(id: string, media: string, start: number, inS: number, outS: number): VideoItem {
  return { id, media_id: media, link: null, start_us: start * S, in_us: inS * S, out_us: outS * S, speed: 1, effects: [],
    transition_in: null, fit: 'contain', transform: { scale: 1, x: 0, y: 0, rotate: 0 }, crop: { l: 0, t: 0, r: 0, b: 0 },
    opacity: 1 } as VideoItem
}

function doc(items: VideoItem[], extra: Partial<VideoTrack> = {}): Timeline {
  return { schema: 1, settings: { width: 1920, height: 1080, fps: { num: 30, den: 1 }, sample_rate: 48000, background: '#000000' },
    tracks: [{ id: 't_v1', kind: 'video', name: 'V1', hidden: false, locked: false, items, ...extra } as VideoTrack],
    markers: [], master: { gain_db: 0, loudness_target: 'off', limiter: true } } as Timeline
}

describe('virtualisation', () => {
  it('the window is the viewport plus one viewport each side', () => {
    expect(visibleWindow(4000, 1000, 100)).toEqual({ t0: 30 * S, t1: 60 * S })
    expect(visibleWindow(0, 1000, 100).t0).toBe(0)
  })
  it('only items overlapping the window, found by binary search', () => {
    const items = Array.from({ length: 2000 }, (_, k) => vitem(`c_${k}`, A, k * 10, 0, 5))     // 0–5, 10–15, …
    const got = visibleItems(items, { t0: 102 * S, t1: 131 * S })
    expect(got.map((i) => i.id)).toEqual(['c_10', 'c_11', 'c_12', 'c_13'])
    expect(visibleItems(items, { t0: 105 * S, t1: 110 * S })).toEqual([])                       // a gap
    expect(visibleItems(items, { t0: 0, t1: 1 })).toHaveLength(1)
    expect(visibleItems([], { t0: 0, t1: S })).toEqual([])
  })
  it('cues and ruler ticks in the window only', () => {
    const cues = [{ start_us: 0, end_us: S }, { start_us: 50 * S, end_us: 52 * S }]
    expect(visibleCues(cues, { t0: 49 * S, t1: 60 * S })).toHaveLength(1)
    expect(visibleTicks(5, { t0: 12 * S, t1: 31 * S }, 1000)).toEqual([10, 15, 20, 25, 30])
  })
  it('filmstrip tiles cover the visible slice of a long clip (the cap bounds the visible tiles)', () => {
    // a 10 000 px clip with 40 px tiles: 250 tiles in all; the old code drew the first 80 only
    expect(filmstripTiles(10_000, 40, 0, 1600)).toHaveLength(40)
    const tail = filmstripTiles(10_000, 40, 9000, 10_600)
    expect(tail[0]).toBe(225)
    expect(tail[tail.length - 1]).toBe(249)                                        // the end of the clip is tiled
    expect(filmstripTiles(10_000, 40, 0, 10_000)).toHaveLength(80)                // never more than the cap
    expect(filmstripTiles(500, 40, -200, 100)).toEqual([0, 1, 2])
    expect(filmstripTiles(500, 40, 600, 900)).toEqual([])
  })
})

describe('two picture players', () => {
  const d = doc([vitem('c_1', A, 0, 0, 3), vitem('c_2', B, 3, 5, 8), vitem('c_3', A, 6, 10, 13), vitem('c_4', A, 9, 2, 5)])
  const empty: Slot = { itemId: null, mediaId: null, ready: false }

  it('nextCut finds the next picture change, including a jump within the same media', () => {
    expect(nextCut(d, 1 * S)).toMatchObject({ at: 3 * S, item: { id: 'c_2' } })
    expect(nextCut(d, 7 * S)).toMatchObject({ at: 9 * S, item: { id: 'c_4' } })      // A 10–13 → A 2–5
    expect(nextCut(d, 10 * S)).toEqual({ at: 12 * S, item: null })                    // the end
  })
  it('pre-loads the next clip into the idle element within 1.5 s, then swaps at the cut', () => {
    const cur = d.tracks[0]!.kind === 'video' ? d.tracks[0]!.items[0]! : null
    let slots: [Slot, Slot] = [{ itemId: 'c_1', mediaId: A, ready: true }, empty]
    expect(decide(slots, 0, cur, nextCut(d, 1 * S), 1 * S).load).toBeNull()              // 2 s away: not yet
    const r = decide(slots, 0, cur, nextCut(d, 1.6 * S), 1.6 * S)
    expect(r).toMatchObject({ visible: 0, load: { slot: 1, item: { id: 'c_2' }, sourceS: 4.8 } })   // pre-roll 0.2 s
    slots = [slots[0], { itemId: 'c_2', mediaId: B, ready: true }]
    expect(decide(slots, 0, cur, nextCut(d, 2.85 * S), 2.85 * S).preroll).toBe(1)          // started hidden 0.15 s ahead
    expect(decide(slots, 0, cur, nextCut(d, 2.5 * S), 2.5 * S).preroll).toBeNull()
    const c2 = (d.tracks[0] as VideoTrack).items[1]!
    expect(decide(slots, 0, c2, nextCut(d, 3 * S), 3 * S)).toMatchObject({ active: 1, visible: 1, swapped: true })
  })
  it('a cut within the same media also uses the idle element (the active one is not re-seeked)', () => {
    const [, , c3, c4] = (d.tracks[0] as VideoTrack).items
    const slots: [Slot, Slot] = [{ itemId: 'c_3', mediaId: A, ready: true }, empty]
    const r = decide(slots, 0, c3!, nextCut(d, 8 * S), 8 * S)
    expect(r.load).toMatchObject({ slot: 1, item: { id: 'c_4' }, sourceS: 1.8 })
    expect(decide([slots[0], { itemId: 'c_4', mediaId: A, ready: true }], 0, c4!, null, 9 * S))
      .toMatchObject({ active: 1, visible: 1 })
  })
  it('not ready at the cut: the last frame is held (late swap); a seek loads into the idle element', () => {
    const c2 = (d.tracks[0] as VideoTrack).items[1]!
    const notReady: [Slot, Slot] = [{ itemId: 'c_1', mediaId: A, ready: true }, { itemId: 'c_2', mediaId: B, ready: false }]
    expect(decide(notReady, 0, c2, null, 3 * S)).toMatchObject({ active: 0, visible: 0, late: true, swapped: false })
    const seek = decide([{ itemId: 'c_1', mediaId: A, ready: true }, empty], 0, c2, null, 4 * S)
    expect(seek).toMatchObject({ visible: 0, late: true, load: { slot: 1, item: { id: 'c_2' }, sourceS: 6 } })
  })
  it('back-to-back short clips and gaps: never more than one visible element', () => {
    const short = doc([vitem('c_a', A, 0, 0, 0.5), vitem('c_b', B, 0.5, 0, 0.5), vitem('c_c', A, 1, 3, 3.5),
      vitem('c_d', B, 5, 0, 1)])
    let slots: [Slot, Slot] = [empty, empty]
    let active: 0 | 1 = 0
    for (let t = 0; t < 6 * S; t += S / 30) {
      const cur = (short.tracks[0] as VideoTrack).items.find((i) => i.start_us <= t && t < i.start_us + (i.out_us - i.in_us)) ?? null
      const r = decide(slots, active, cur, nextCut(short, t), t)
      expect(r.visible === null || r.visible === 0 || r.visible === 1).toBe(true)
      if (r.visible !== null) expect(slots[r.visible].itemId === null || r.late || slots[r.visible].itemId === cur?.id).toBe(true)
      active = r.active
      if (r.load) {                                   // the element loads instantly in this model
        const next = [...slots] as [Slot, Slot]
        next[r.load.slot] = { itemId: r.load.item.id, mediaId: r.load.item.media_id, ready: true }
        slots = next
      }
    }
  })
  it('object-position shows a static transform.x for a cover fit', () => {
    expect(objectPositionX(0, 1920, 1080, 1080, 1920)).toBe(50)
    const p = objectPositionX(0.79, 1920, 1080, 1080, 1920)             // face on the left → image moved right
    expect(p).toBeLessThan(20)
    expect(objectPositionX(-0.79, 1920, 1080, 1080, 1920)).toBeGreaterThan(80)
    expect(objectPositionX(0.5, 1080, 1920, 1080, 1920)).toBe(50)       // no excess: nothing to move
  })
})

describe('plan on the timeline', () => {
  const plan: CutPlan = { version: 1, goal: 'remove_silences', sequence_id: 'f'.repeat(32), base_revision: 3, params: {},
    ripple_tracks: ['t_v1', 't_a1'], ops: [
      { id: 'o_1', op: 'remove_range', start_us: 10 * S, end_us: 12 * S, reason: 'r', evidence: [], enabled: true },
      { id: 'o_2', op: 'remove_range', start_us: 12 * S, end_us: 13 * S, reason: 'r', evidence: [], enabled: true },
      { id: 'o_3', op: 'remove_range', start_us: 20 * S, end_us: 25 * S, reason: 'r', evidence: [], enabled: true },
      { id: 'o_4', op: 'add_marker', at_us: 30 * S, label: 'Scene', reason: 'r', evidence: [], enabled: true }] }
  const tl = { ...doc([]), tracks: [...doc([]).tracks, { id: 't_a1', kind: 'audio', name: 'D', items: [] },
    { id: 't_a2', kind: 'audio', name: 'Music', role: 'music', items: [] }] } as unknown as Timeline

  it('shades enabled removals (merged) on the ripple tracks only; music is shown unaffected', () => {
    const sh = planShading(plan, new Set(['o_1', 'o_2', 'o_4']), tl)
    expect(sh.ranges).toEqual([[10 * S, 13 * S]])
    expect([...sh.tracks]).toEqual(['t_v1', 't_a1'])
    expect([...sh.unaffected]).toEqual(['t_a2'])
    expect(sh.ticks).toEqual([{ at: 30 * S, kind: 'marker', id: 'o_4', label: 'Scene' }])
    expect(shadeGeometry(sh.ranges, 40)).toEqual([{ left: 400, width: 120 }])
  })
  it('running totals follow the toggles', () => {
    expect(planTotals(plan, new Set(['o_1', 'o_3']))).toEqual({ enabled: 2, of: 4, removedUs: 7 * S })
    expect(planTotals(plan, new Set())).toEqual({ enabled: 0, of: 4, removedUs: 0 })
  })
})
