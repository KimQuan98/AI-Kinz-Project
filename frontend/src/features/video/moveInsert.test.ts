// Clip drag: ordinary moves into free space, and inserting / reordering when a clip is dropped onto
// occupied space (owner request after M6 S4). moveOrInsertClips never overwrites, shortens or deletes
// a clip, keeps links, and refuses the whole edit with a reason when it cannot be done safely.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Timeline } from '../../types/video'
import {
  type EditResult, type Item, type MediaInfo, addClip, appendClip, check, insertSummary, itemEnd, itemLen,
  moveClips, moveOrInsertClips, sameTimeline, setTrackProps, trimClip,
} from './commands'

const FIX = fileURLToPath(new URL('../../../../tests/fixtures/timeline/commands/', import.meta.url))
const A = 'a'.repeat(32), B = 'b'.repeat(32), C = 'c'.repeat(32)      // A: video+sound 10 s, B: video 6 s, C: music 30 s
const base = JSON.parse(readFileSync(join(FIX, 'base.json'), 'utf-8')) as { media: Record<string, Omit<MediaInfo, 'id'>>; timeline: Timeline }
const MEDIA = new Map<string, MediaInfo>(Object.entries(base.media).map(([id, m]) => [id, { id, ...m }]))
const m = (id: string) => MEDIA.get(id)!
const fresh = () => structuredClone(base.timeline)
const S = 1_000_000

function ok(r: EditResult): Timeline & { _r?: EditResult } {
  if (!r.ok) throw new Error(`expected success, got: ${r.error}`)
  return r.doc
}
const items = (doc: Timeline, trackId: string) => (doc.tracks.find((t) => t.id === trackId) as { items: Item[] }).items
const all = (doc: Timeline) => doc.tracks.flatMap((t) => (t.kind === 'caption' ? [] : (t.items as Item[])))
/** Every clip's identity and source: id, media, in/out, speed, link and timeline length. */
const sources = (doc: Timeline) => all(doc).map((i) => ({ id: i.id, media: i.media_id, in: i.in_us, out: i.out_us, speed: i.speed,
  link: i.link, len: itemLen(i) })).sort((a, b) => (a.id < b.id ? -1 : 1))

let seed = 0
beforeEach(() => { seed = 0; vi.spyOn(Math, 'random').mockImplementation(() => ((seed = (seed * 9301 + 49297) % 233280) / 233280)) })
afterEach(() => { vi.restoreAllMocks() })

/** V1: Clip 1 = interview (A, linked to its sound on A1) 0–10 s, Clip 2 = b-roll (B, picture only) 10–16 s. */
function twoClips() {
  const doc = ok(appendClip(ok(addClip(fresh(), m(A), 0, MEDIA)), m(B), MEDIA))
  const [c1, c2] = items(doc, 't_v1') as [Item, Item]
  return { doc, c1, c2, a1: items(doc, 't_a1')[0]! }
}

describe('ordinary movement into free space is unchanged', () => {
  it('moves Clip 2 to an empty earlier position: a plain move, no insert', () => {
    const { doc: d0, c2 } = twoClips()
    const doc = ok(moveClips(d0, [c2.id], 10 * S, MEDIA))                  // Clip 2 to 20–26 s, a gap at 10–20 s
    const r = moveOrInsertClips(doc, [c2.id], -8 * S, MEDIA)             // back to 12 s: free space
    const out = ok(r)
    expect(r.ok && r.insert).toBeUndefined()
    expect(items(out, 't_v1').find((i) => i.id === c2.id)!.start_us).toBe(12 * S)
    expect(r).toEqual(moveClips(doc, [c2.id], -8 * S, MEDIA))          // identical to the old command
  })
  it('a linked clip moves with its sound into free space', () => {
    const { doc: d0, c1, a1 } = twoClips()
    const doc = ok(moveClips(d0, [items(d0, 't_v1')[1]!.id], 30 * S, MEDIA))     // Clip 2 out of the way
    const out = ok(moveOrInsertClips(doc, [c1.id], 3 * S, MEDIA))
    expect(items(out, 't_v1').find((i) => i.id === c1.id)!.start_us).toBe(3 * S)
    expect(items(out, 't_a1').find((i) => i.id === a1.id)!.start_us).toBe(3 * S)
  })
})

describe('insert / reorder on occupied space', () => {
  it('drops Clip 2 at 0 s: it goes before Clip 1, which moves later with its linked sound; nothing is lost', () => {
    const { doc, c1, c2, a1 } = twoClips()
    const before = structuredClone(doc)
    const r = moveOrInsertClips(doc, [c2.id], -10 * S, MEDIA)
    const out = ok(r)
    expect(doc).toEqual(before)                                            // the input is not changed (undo keeps it)
    const v = items(out, 't_v1')
    expect(v.map((i) => i.id)).toEqual([c2.id, c1.id])                     // reordered
    expect(v[0]!.start_us).toBe(0)
    expect(v[1]!.start_us).toBe(6 * S)                                     // Clip 1 starts where Clip 2 ends
    expect(items(out, 't_a1').find((i) => i.id === a1.id)!.start_us).toBe(6 * S)     // the link stays in sync
    expect(sources(out)).toEqual(sources(doc))                             // same clips, same in/out, speed, links
    expect(check(out, MEDIA)).toBeNull()
    expect(r.ok && r.insert).toMatchObject({ atUs: 0, shiftUs: 6 * S, shifted: 2, tracks: ['Video 1', 'Dialogue'],
      relative: { place: 'before', name: '“interview.mp4”' } })
    expect(insertSummary(r.ok ? r.insert! : (null as never))).toBe(
      'Insert before “interview.mp4”: 2 clips on Video 1, Dialogue move 6.00 s later. Nothing is deleted or shortened. Other tracks, captions and markers stay where they are.')
  })
  it('a drop in the first half of a clip goes before it, in the second half after it', () => {
    const { doc, c1, c2 } = twoClips()
    const early = ok(moveOrInsertClips(doc, [c2.id], -7 * S, MEDIA))     // 3 s: first half of Clip 1
    expect(items(early, 't_v1').map((i) => i.id)).toEqual([c2.id, c1.id])
    const late = moveOrInsertClips(doc, [c1.id], 14 * S, MEDIA)            // Clip 1 to 14 s: second half of Clip 2 (10–16)
    const out = ok(late)
    expect(items(out, 't_v1').map((i) => [i.id, i.start_us])).toEqual([[c2.id, 10 * S], [c1.id, 16 * S]])
    expect(late.ok && late.insert).toMatchObject({ relative: { place: 'after' }, shiftUs: 0, shifted: 0 })
  })
  it('the dragged linked clip and its sound are inserted together; the clips after move on both tracks', () => {
    // V1: b-roll 0–6, interview 6–16 (sound on A1 6–16). Drag the interview to 0: before the b-roll.
    const d0 = ok(appendClip(ok(addClip(fresh(), m(B), 0, MEDIA)), m(A), MEDIA))
    const [broll, iv] = items(d0, 't_v1') as [Item, Item]
    const out = ok(moveOrInsertClips(d0, [iv.id], -6 * S, MEDIA))
    expect(items(out, 't_v1').map((i) => [i.id, i.start_us])).toEqual([[iv.id, 0], [broll.id, 10 * S]])
    const snd = items(out, 't_a1')[0]!
    expect([snd.start_us, snd.link]).toEqual([0, iv.link])
    expect(sources(out)).toEqual(sources(d0))
  })
  it('keeps the gaps between the clips that move later', () => {
    const { doc: d0, c2 } = twoClips()
    const d1 = ok(appendClip(d0, m(B), MEDIA))                             // b-roll #2 at 16–22
    const third = items(d1, 't_v1')[2]!
    const d2 = ok(moveClips(d1, [third.id], 4 * S, MEDIA))                 // 20–26: a 4 s gap after Clip 2
    const out = ok(moveOrInsertClips(d2, [third.id], -20 * S, MEDIA))      // to 0 s
    const v = items(out, 't_v1')
    expect(v.map((i) => i.start_us)).toEqual([0, 6 * S, 16 * S])          // gap 0 → Clip 1 6–16, Clip 2 16–22
    expect(v[2]!.id).toBe(c2.id)
  })
  it('inserts on another track of the same kind (drag down onto an occupied track)', () => {
    const d0 = ok(addClip(fresh(), m(C), 0, MEDIA, { audioTrack: 't_a2' }))      // music on A2 0–30
    const music = items(d0, 't_a2')[0]!
    const d1 = ok(addClip(d0, m(A), 0, MEDIA))                                    // interview V1 + A1 0–10
    const snd = items(d1, 't_a1')[0]!
    // Drag the interview's sound onto A2 at 0 s: the music is moved later, the picture stays on V1.
    const r = moveOrInsertClips(d1, [snd.id], 0, MEDIA, 1)
    const out = ok(r)
    expect(items(out, 't_a2').map((i) => [i.id, i.start_us])).toEqual([[snd.id, 0], [music.id, 10 * S]])
    expect(items(out, 't_v1')[0]!.start_us).toBe(0)
  })
})

describe('refused as a whole, with a reason', () => {
  it('refuses when a clip on a linked track would have to be cut in two', () => {
    // V1: b-roll 0–6, interview 10–20 (sound A1 10–20); A1 also holds music 0–8 (trimmed).
    const d0 = ok(addClip(fresh(), m(C), 0, MEDIA, { audioTrack: 't_a1' }))
    const music = items(d0, 't_a1')[0]!
    const d1 = ok(trimClip(d0, music.id, 'end', 8 * S, MEDIA))
    const d2 = ok(addClip(d1, m(B), 0, MEDIA))
    const d3 = ok(addClip(d2, m(A), 10 * S, MEDIA))
    const iv = items(d3, 't_v1').find((i) => i.media_id === A)!
    // Dropped at 4 s (second half of the b-roll): after it at 6 s, where the music on A1 runs until 8 s.
    const r = moveOrInsertClips(d3, [iv.id], -6 * S, MEDIA)
    expect(r.ok).toBe(false)
    expect(!r.ok && r.error).toMatch(/“music\.mp3” on “Dialogue” would have to be cut in two/)
  })
  it('refuses when the clips that must move later are on a locked track', () => {
    const { doc, c2 } = twoClips()
    const locked = setTrackProps(doc, 't_a1', { locked: true })           // Clip 1's sound (Dialogue) is locked
    const r = moveOrInsertClips(locked, [c2.id], -10 * S, MEDIA)
    expect(r.ok).toBe(false)
    expect(!r.ok && r.error).toMatch(/“Dialogue” is locked/)
  })
  it('refuses dragging a clip on a locked track, or onto a locked track', () => {
    const { doc, c2 } = twoClips()
    const r1 = moveOrInsertClips(setTrackProps(doc, 't_v1', { locked: true }), [c2.id], -10 * S, MEDIA)
    expect(!r1.ok && r1.error).toMatch(/locked/)
    const d0 = ok(addClip(fresh(), m(C), 0, MEDIA, { audioTrack: 't_a2' }))
    const d1 = setTrackProps(ok(addClip(d0, m(A), 0, MEDIA)), 't_a2', { locked: true })
    const r2 = moveOrInsertClips(d1, [items(d1, 't_a1')[0]!.id], 0, MEDIA, 1)
    expect(!r2.ok && r2.error).toMatch(/“Music” is locked/)
  })
  it('a refusal changes nothing', () => {
    const { doc, c2 } = twoClips()
    const locked = setTrackProps(doc, 't_a1', { locked: true })
    const copy = structuredClone(locked)
    moveOrInsertClips(locked, [c2.id], -10 * S, MEDIA)
    expect(locked).toEqual(copy)
  })
})

describe('every insert result is a valid document', () => {
  it('drops Clip 2 at every frame from 0 to 20 s: valid, nothing lost, nothing overlaps', () => {
    const { doc, c2 } = twoClips()
    for (let t = 0; t <= 20 * S; t += S / 3) {
      const r = moveOrInsertClips(doc, [c2.id], t - c2.start_us, MEDIA)
      const out = ok(r)
      expect(check(out, MEDIA)).toBeNull()
      expect(sources(out)).toEqual(sources(doc))
      expect(Math.max(...all(out).map(itemEnd))).toBeLessThanOrEqual(26 * S)
    }
  })
})

describe('the middle of a clip moves it, at every width', () => {
  it('trim zones are 7 px, never more than a quarter of the clip', async () => {
    const { edgeZonePx } = await import('./dragZones')
    expect([400, 28, 20, 14, 8, 4].map(edgeZonePx)).toEqual([7, 7, 5, 3, 2, 1])
    for (let w = 4; w <= 60; w++) expect(w - 2 * edgeZonePx(w)).toBeGreaterThanOrEqual(w / 2)   // at least half is "move"
  })
})

describe('a drag released where it started is not an edit (owner review after 6ec8554)', () => {
  it('a zero move, a sub-frame move and a track shift back home all equal the original timeline', () => {
    const { doc, c1, c2 } = twoClips()
    for (const r of [moveOrInsertClips(doc, [c2.id], 0, MEDIA), moveOrInsertClips(doc, [c1.id], 0, MEDIA),
      moveOrInsertClips(doc, [c2.id], 1000, MEDIA), moveClips(doc, [c1.id], 0, MEDIA, 0)]) {
      const out = ok(r)
      expect(out).not.toBe(doc)                                     // a new document, so identity is not enough
      expect(sameTimeline(out, doc)).toBe(true)
    }
  })
  it('a trim dragged back to the same edge is no edit either', () => {
    const { doc, c2 } = twoClips()
    expect(sameTimeline(ok(trimClip(doc, c2.id, 'end', itemEnd(c2), MEDIA)), doc)).toBe(true)
  })
  it('a real move, an insert and a real trim are edits', () => {
    const { doc, c1, c2 } = twoClips()
    expect(sameTimeline(ok(moveOrInsertClips(doc, [c2.id], 20 * S, MEDIA)), doc)).toBe(false)      // move
    const ins = moveOrInsertClips(doc, [c2.id], -10 * S, MEDIA)                                     // reorder
    expect(ins.ok && ins.insert).toBeTruthy()
    expect(sameTimeline(ok(ins), doc)).toBe(false)
    expect(sameTimeline(ok(trimClip(doc, c1.id, 'end', 5 * S, MEDIA)), doc)).toBe(false)           // trim
  })
  it('compares content: the order of the items on a track does not count, every other value does', () => {
    const { doc } = twoClips()
    const a = structuredClone(doc), b = structuredClone(doc)
    ;(b.tracks.find((t) => t.id === 't_v1') as { items: Item[] }).items.reverse()
    expect(sameTimeline(a, b)).toBe(true)
    ;(b.tracks.find((t) => t.id === 't_v1') as { items: Item[] }).items[0]!.in_us += 1
    expect(sameTimeline(a, b)).toBe(false)
    const c = structuredClone(doc)
    c.tracks.find((t) => t.id === 't_v1')!.name = 'Renamed'
    expect(sameTimeline(doc, c)).toBe(false)
  })
})
