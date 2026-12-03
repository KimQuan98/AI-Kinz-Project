import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AudioItem, Timeline, VideoItem } from '../../types/video'
import {
  type EditResult, type Item, type MediaInfo, addClip, addTrack, appendClip, check, findItem, itemEnd, itemFrames, itemLen,
  liftDelete, linkClips, moveClips, removeTrack, rippleDelete, roundHalfEven, sequenceDurationUs, setClipProps,
  setTrackProps, snapDelta, snapPoints, splitAt, splitTransition, toFrame, trimClip, unlinkClips, nudge, setItemTimes, moveTrack,
  renameTrack, setTrackRole,
} from './commands'
import { frameOf } from './time'

const FIX = fileURLToPath(new URL('../../../../tests/fixtures/timeline/', import.meta.url))
const CMD = join(FIX, 'commands')
const A = 'a'.repeat(32), B = 'b'.repeat(32), C = 'c'.repeat(32), D = 'd'.repeat(32)

const base = JSON.parse(readFileSync(join(CMD, 'base.json'), 'utf-8')) as { media: Record<string, Omit<MediaInfo, 'id'>>; timeline: Timeline }
const MEDIA = new Map<string, MediaInfo>(Object.entries(base.media).map(([id, m]) => [id, { id, ...m }]))
const m = (id: string) => MEDIA.get(id)!
const fresh = () => structuredClone(base.timeline)

function ok(r: EditResult): Timeline {
  if (!r.ok) throw new Error(`expected success, got: ${r.error}`)
  return r.doc
}
const items = (doc: Timeline, trackId: string) => (doc.tracks.find((t) => t.id === trackId) as { items: Item[] }).items

// Deterministic ids for the fixtures written for the Python side.
let seed = 0
beforeEach(() => { seed = 0; vi.spyOn(Math, 'random').mockImplementation(() => ((seed = (seed * 9301 + 49297) % 233280) / 233280)) })
afterEach(() => { vi.restoreAllMocks() })

describe('arithmetic matches the server', () => {
  it('rounds halves to even like Python round()', () => {
    expect([0.5, 1.5, 2.5, 3.5, 2.4, 2.6].map(roundHalfEven)).toEqual([0, 2, 2, 4, 2, 3])
    expect(itemLen({ in_us: 0, out_us: 1_000_001, speed: 2 })).toBe(500_000)      // Python: round(500000.5) == 500000
    expect(itemLen({ in_us: 0, out_us: 1_000_003, speed: 2 })).toBe(500_002)
  })
  it('splits transitions as §4.2.1', () => {
    expect(splitTransition(15)).toEqual([7, 8])
    expect(splitTransition(1)).toEqual([0, 1])
  })
})

// ── the shared fixtures, read by pytest too ────────────────────────────────

interface Fixture {
  description: string
  media: Record<string, Omit<MediaInfo, 'id'>>
  timeline: Timeline
  expect: { valid: boolean; duration_us?: number; frames?: Record<string, [number, number]>; transition?: { item: string; d: number; L: number; R: number } }
}

function withDefaults(raw: Timeline): Timeline {
  const doc = structuredClone(raw)
  doc.settings.sample_rate ??= 48000
  doc.markers ??= []
  for (const t of doc.tracks) {
    if (t.kind === 'caption') { t.cues ??= []; continue }
    t.items ??= []
    for (const i of t.items as Item[]) { i.speed ??= 1; i.link ??= null; i.transition_in ??= null; i.effects ??= [] }
  }
  return doc
}

describe('shared timeline fixtures agree with the server', () => {
  const files = readdirSync(FIX).filter((f: string) => f.endsWith('.json')).sort()
  it('finds the fixtures', () => { expect(files.length).toBeGreaterThanOrEqual(14) })
  for (const f of files) {
    it(f, () => {
      const fx = JSON.parse(readFileSync(join(FIX, f), 'utf-8')) as Fixture
      const media = new Map(Object.entries(fx.media).map(([id, x]) => [id, { id, ...x } as MediaInfo]))
      const doc = withDefaults(fx.timeline)
      const err = check(doc, media)
      expect(err === null, `${fx.description} → ${err}`).toBe(fx.expect.valid)
      if (!fx.expect.valid) return
      expect(sequenceDurationUs(doc)).toBe(fx.expect.duration_us)
      for (const [id, frames] of Object.entries(fx.expect.frames ?? {})) {
        const found = findItem(doc, id)!
        const g = found.track.kind === 'audio' ? { num: doc.settings.sample_rate, den: 1 } : doc.settings.fps
        expect(itemFrames(found.item, g), id).toEqual(frames)
      }
      if (fx.expect.transition) {
        const tr = findItem(doc, fx.expect.transition.item)!.item.transition_in!
        const d = Math.max(1, frameOf(tr.duration_us, doc.settings.fps))
        expect([d, ...splitTransition(d)]).toEqual([fx.expect.transition.d, fx.expect.transition.L, fx.expect.transition.R])
      }
    })
  }
})

// ── commands ───────────────────────────────────────────────────────────────

describe('add', () => {
  it('a video with sound becomes a linked video + dialogue clip', () => {
    const doc = ok(addClip(fresh(), m(A), 1_234_567, MEDIA))
    const [v] = items(doc, 't_v1'), [a] = items(doc, 't_a1')
    expect(v!.link).toBeTruthy()
    expect(a!.link).toBe(v!.link)
    expect(v!.start_us).toBe(toFrame(1_234_567, doc.settings.fps))             // on the frame grid
    expect(itemLen(v!)).toBe(10_000_000)
  })
  it('never overwrites: a second clip at the same spot goes after the first', () => {
    const one = ok(addClip(fresh(), m(A), 0, MEDIA))
    const r = addClip(one, m(A), 2_000_000, MEDIA)
    const two = ok(r)
    expect(r.ok && r.note).toMatch(/after/)
    expect(items(two, 't_v1').map((i) => i.start_us)).toEqual([0, 10_000_000])
  })
  it('images get 5 s on the video track; audio files go to an audio track', () => {
    const doc = ok(addClip(ok(addClip(fresh(), m(D), 0, MEDIA)), m(C), 0, MEDIA))
    expect(items(doc, 't_v1').map(itemLen)).toEqual([5_000_000])
    expect(items(doc, 't_a1')[0]!.media_id).toBe(C)
    expect(items(doc, 't_v1')[0]!.link).toBeNull()
  })
  it('append goes after the last clip', () => {
    const doc = ok(appendClip(ok(addClip(fresh(), m(B), 0, MEDIA)), m(A), MEDIA))
    expect(items(doc, 't_v1').map((i) => i.start_us)).toEqual([0, 6_000_000])
  })
})

describe('move', () => {
  const two = () => ok(appendClip(ok(addClip(fresh(), m(A), 0, MEDIA)), m(B), MEDIA))      // A 0–10 s, B 10–16 s
  it('moves linked clips together, on the frame grid', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const v = items(doc, 't_v1')[0]!
    const moved = ok(moveClips(doc, [v.id], 1_010_000, MEDIA))
    expect(items(moved, 't_v1')[0]!.start_us).toBe(toFrame(1_010_000, doc.settings.fps))
    expect(items(moved, 't_a1')[0]!.start_us).toBe(items(moved, 't_v1')[0]!.start_us)
  })
  it('refuses overlaps and never goes before 0', () => {
    const doc = two()
    const b = items(doc, 't_v1')[1]!
    expect(moveClips(doc, [b.id], -3_000_000, MEDIA)).toMatchObject({ ok: false })
    const a = items(doc, 't_v1')[0]!
    const back = ok(moveClips(ok(moveClips(doc, [a.id], 0, MEDIA)), [a.id], -5_000_000, MEDIA))
    expect(items(back, 't_v1')[0]!.start_us).toBe(0)
  })
  it('moves a clip to another video track; its linked audio stays on its track', () => {
    const doc0 = ok(addTrack(ok(addClip(fresh(), m(A), 0, MEDIA)), 'video'))
    const v = items(doc0, 't_v1')[0]!
    const doc = ok(moveClips(doc0, [v.id], 0, MEDIA, -1))
    const top = doc.tracks[0]!
    expect(top.kind === 'video' && top.items.length).toBe(1)
    expect(items(doc, 't_v1')).toHaveLength(0)
    expect(items(doc, 't_a1')).toHaveLength(1)
  })
  it('refuses to change a locked track', () => {
    const doc = setTrackProps(ok(addClip(fresh(), m(A), 0, MEDIA)), 't_a1', { locked: true })
    expect(moveClips(doc, [items(doc, 't_v1')[0]!.id], 1_000_000, MEDIA)).toMatchObject({ ok: false, error: expect.stringMatching(/locked/) })
  })
})

describe('trim', () => {
  it('start edge moves start and in point together, with the linked clip', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const v = items(doc, 't_v1')[0]!
    const t = ok(trimClip(doc, v.id, 'start', 2_000_000, MEDIA))
    for (const it of [items(t, 't_v1')[0]!, items(t, 't_a1')[0]!]) {
      expect([it.start_us, it.in_us, it.out_us]).toEqual([2_000_000, 2_000_000, 10_000_000])
    }
  })
  it('cannot extend past the source file or before its start', () => {
    const doc = ok(addClip(fresh(), m(B), 1_000_000, MEDIA))
    const id = items(doc, 't_v1')[0]!.id
    const longer = ok(trimClip(doc, id, 'end', 60_000_000, MEDIA))
    expect(itemEnd(items(longer, 't_v1')[0]!)).toBe(7_000_000)                 // B is 6 s long
    const earlier = ok(trimClip(doc, id, 'start', 0, MEDIA))
    expect(items(earlier, 't_v1')[0]!.start_us).toBe(1_000_000)               // in point is already 0
  })
  it('stops at the neighbouring clip', () => {
    const doc = ok(appendClip(ok(addClip(fresh(), m(B), 0, MEDIA)), m(B), MEDIA))   // 0–6, 6–12
    const second = items(doc, 't_v1')[1]!
    const shorter = ok(trimClip(doc, second.id, 'start', 8_000_000, MEDIA))
    const back = ok(trimClip(shorter, second.id, 'start', 1_000_000, MEDIA))
    expect(items(back, 't_v1')[1]!.start_us).toBe(6_000_000)
  })
  it('works at 29.97 fps and stays on the frame grid', () => {
    const d0 = fresh(); d0.settings.fps = { num: 30000, den: 1001 }
    const doc = ok(addClip(d0, m(B), 0, MEDIA))
    const id = items(doc, 't_v1')[0]!.id
    const t = ok(trimClip(doc, id, 'end', 3_333_333, MEDIA))
    const end = itemEnd(items(t, 't_v1')[0]!)
    expect(toFrame(end, d0.settings.fps)).toBe(end)
    expect(check(t, MEDIA)).toBeNull()
  })
})

describe('split, delete, ripple', () => {
  it('split at the playhead keeps the total length; right halves stay linked to each other', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const r = splitAt(doc, 4_000_000, [], MEDIA)
    const s = ok(r)
    const v = items(s, 't_v1'), a = items(s, 't_a1')
    expect(v.map((i) => [i.start_us, i.in_us, i.out_us])).toEqual([[0, 0, 4_000_000], [4_000_000, 4_000_000, 10_000_000]])
    expect(v[1]!.link).toBe(a[1]!.link)
    expect(v[1]!.link).not.toBe(v[0]!.link)
    expect(r.ok && r.select).toHaveLength(2)
  })
  it('split refuses when nothing is under the playhead and skips unrelated clips on locked tracks', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    expect(splitAt(doc, 20_000_000, [], MEDIA)).toMatchObject({ ok: false })
    const unlinked = ok(unlinkClips(doc, [items(doc, 't_v1')[0]!.id], MEDIA))
    const locked = setTrackProps(unlinked, 't_a1', { locked: true })
    const s = ok(splitAt(locked, 4_000_000, [], MEDIA))
    expect(items(s, 't_v1')).toHaveLength(2)
    expect(items(s, 't_a1')).toHaveLength(1)
    expect(items(s, 't_v1').every((i) => i.link === null)).toBe(true)
  })
  it('lift delete leaves the gap; ripple delete closes it', () => {
    const doc = ok(appendClip(ok(appendClip(ok(addClip(fresh(), m(B), 0, MEDIA)), m(B), MEDIA)), m(B), MEDIA))
    const mid = items(doc, 't_v1')[1]!.id
    expect(items(ok(liftDelete(doc, [mid], MEDIA)), 't_v1').map((i) => i.start_us)).toEqual([0, 12_000_000])
    expect(items(ok(rippleDelete(doc, [mid], MEDIA)), 't_v1').map((i) => i.start_us)).toEqual([0, 6_000_000])
  })
  it('deleting a video clip deletes its linked audio', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const after = ok(liftDelete(doc, [items(doc, 't_v1')[0]!.id], MEDIA))
    expect(items(after, 't_a1')).toHaveLength(0)
  })
})

describe('locked tracks: an edit touching any locked clip is refused as a whole', () => {
  // A video with sound on t_v1 + t_a1 (linked), the audio track locked.
  const lockedPartner = () => setTrackProps(ok(addClip(fresh(), m(A), 0, MEDIA)), 't_a1', { locked: true })
  const vid = (d: Timeline) => items(d, 't_v1')[0]!.id
  const aud = (d: Timeline) => items(d, 't_a1')[0]!.id
  function refused(doc: Timeline, run: (d: Timeline) => EditResult, why = /locked/) {
    const before = JSON.stringify(doc)
    const r = run(doc)
    expect(r).toMatchObject({ ok: false, error: expect.stringMatching(why) })
    expect(JSON.stringify(doc)).toBe(before)                     // the input is never touched
  }
  it('speed cannot change a linked partner on a locked track', () => {
    const doc = lockedPartner()
    refused(doc, (d) => setClipProps(d, vid(d), { speed: 2 }, MEDIA), /locked, and a linked clip is on it/)
    // Properties that only touch the unlocked clip still work.
    const op = ok(setClipProps(doc, vid(doc), { opacity: 0.5 }, MEDIA))
    expect((items(op, 't_v1')[0] as VideoItem).opacity).toBe(0.5)
    expect(items(op, 't_a1')[0]).toEqual(items(doc, 't_a1')[0])
  })
  it('unlink cannot modify a locked partner', () => {
    const doc = lockedPartner()
    refused(doc, (d) => unlinkClips(d, [vid(d)], MEDIA))
    refused(doc, (d) => unlinkClips(d, [aud(d)], MEDIA))
  })
  it('link cannot modify a clip on a locked track', () => {
    const pair = ok(addClip(fresh(), m(A), 0, MEDIA))
    const un = ok(unlinkClips(pair, [vid(pair)], MEDIA))
    for (const track of ['t_v1', 't_a1']) {
      const doc = setTrackProps(un, track, { locked: true })
      refused(doc, (d) => linkClips(d, [vid(d), aud(d)], MEDIA))
    }
  })
  it('link refuses a clip that is already linked to another clip', () => {
    const two = ok(addClip(ok(addClip(fresh(), m(A), 0, MEDIA)), m(A), 20_000_000, MEDIA))
    const [v1, v2] = items(two, 't_v1'), [a1] = items(two, 't_a1')
    expect(v1!.link).toBe(a1!.link)
    refused(two, (d) => linkClips(d, [v2!.id, a1!.id], MEDIA), /already linked/)
    refused(two, (d) => linkClips(d, [v1!.id, a1!.id], MEDIA), /already linked/)
  })
  it('move, trim, split, lift and ripple delete refuse a locked partner and change nothing', () => {
    const doc = lockedPartner()
    refused(doc, (d) => moveClips(d, [vid(d)], 1_000_000, MEDIA))
    refused(doc, (d) => moveClips(d, [vid(d)], 0, MEDIA, 1))
    refused(doc, (d) => trimClip(d, vid(d), 'end', 5_000_000, MEDIA))
    refused(doc, (d) => trimClip(d, vid(d), 'start', 2_000_000, MEDIA))
    refused(doc, (d) => splitAt(d, 4_000_000, [vid(d)], MEDIA))
    refused(doc, (d) => splitAt(d, 4_000_000, [], MEDIA))       // playhead split: the partner is under the cut
    refused(doc, (d) => liftDelete(d, [vid(d)], MEDIA))
    refused(doc, (d) => rippleDelete(d, [vid(d)], MEDIA))
  })
  it('a clip on a locked track itself is refused by every clip command', () => {
    const doc = setTrackProps(ok(addClip(fresh(), m(B), 0, MEDIA)), 't_v1', { locked: true })
    const id = vid(doc)
    refused(doc, (d) => moveClips(d, [id], 1_000_000, MEDIA))
    refused(doc, (d) => trimClip(d, id, 'end', 3_000_000, MEDIA))
    refused(doc, (d) => splitAt(d, 3_000_000, [id], MEDIA))
    refused(doc, (d) => liftDelete(d, [id], MEDIA))
    refused(doc, (d) => rippleDelete(d, [id], MEDIA))
    refused(doc, (d) => setClipProps(d, id, { opacity: 0.2 }, MEDIA))
    refused(doc, (d) => setClipProps(d, id, { speed: 2 }, MEDIA))
    expect(splitAt(doc, 3_000_000, [], MEDIA)).toMatchObject({ ok: false })   // nothing unlocked under the playhead
  })
  it('moving onto a locked track, and removing a locked track, are refused', () => {
    const doc0 = ok(addTrack(ok(addClip(fresh(), m(B), 0, MEDIA)), 'video'))
    const top = doc0.tracks[0]!.id
    refused(setTrackProps(doc0, top, { locked: true }), (d) => moveClips(d, [vid(d)], 0, MEDIA, -1))
    refused(setTrackProps(doc0, top, { locked: true }), (d) => removeTrack(d, top))
  })
  it('a split whose partner ends before the cut leaves the new right half unlinked', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const shortAudio = ok(unlinkClips(doc, [vid(doc)], MEDIA))
    const relinked = ok(linkClips(ok(trimClip(shortAudio, aud(shortAudio), 'end', 3_000_000, MEDIA)), [vid(shortAudio), aud(shortAudio)], MEDIA))
    const s = ok(splitAt(relinked, 6_000_000, [vid(relinked)], MEDIA))
    const [left, right] = items(s, 't_v1')
    expect(left!.link).toBe(items(s, 't_a1')[0]!.link)
    expect(right!.link).toBeNull()
  })
})

describe('adding a video with sound never drops the sound silently', () => {
  const allAudioLocked = () => setTrackProps(setTrackProps(fresh(), 't_a1', { locked: true }), 't_a2', { locked: true })
  it('refuses, and explains why, when every audio track is locked', () => {
    const doc = allAudioLocked()
    const before = JSON.stringify(doc)
    const r = addClip(doc, m(A), 0, MEDIA)
    expect(r).toMatchObject({ ok: false, code: 'no_audio_track', error: expect.stringMatching(/sound.*locked.*picture only/) })
    expect(appendClip(doc, m(A), MEDIA)).toMatchObject({ ok: false, code: 'no_audio_track' })
    expect(JSON.stringify(doc)).toBe(before)
  })
  it('adds the picture only when the user explicitly asks for it', () => {
    const doc = ok(addClip(allAudioLocked(), m(A), 0, MEDIA, { videoOnly: true }))
    expect(items(doc, 't_v1')).toHaveLength(1)
    expect(items(doc, 't_v1')[0]!.link).toBeNull()
    expect(items(doc, 't_a1')).toHaveLength(0)
    expect(check(doc, MEDIA)).toBeNull()
  })
  it('a video without sound, and an audio file, are unaffected', () => {
    expect(ok(addClip(allAudioLocked(), m(B), 0, MEDIA)).tracks.length).toBe(4)
    expect(addClip(allAudioLocked(), m(C), 0, MEDIA)).toMatchObject({ ok: false, error: 'There is no unlocked audio track.' })
    // videoOnly never turns an audio file into nothing.
    expect(addClip(allAudioLocked(), m(C), 0, MEDIA, { videoOnly: true })).toMatchObject({ ok: false })
  })
  it('with one audio track unlocked, the linked pair goes there', () => {
    const doc = ok(addClip(setTrackProps(fresh(), 't_a1', { locked: true }), m(A), 0, MEDIA))
    expect(items(doc, 't_a2')).toHaveLength(1)
    expect(items(doc, 't_a2')[0]!.link).toBe(items(doc, 't_v1')[0]!.link)
  })
})

describe('link, clip controls, tracks, snapping', () => {
  it('unlink then link again', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const [v] = items(doc, 't_v1'), [a] = items(doc, 't_a1')
    const un = ok(unlinkClips(doc, [v!.id], MEDIA))
    expect(items(un, 't_v1')[0]!.link).toBeNull()
    const moved = ok(moveClips(un, [v!.id], 1_000_000, MEDIA))
    expect(items(moved, 't_a1')[0]!.start_us).toBe(0)                         // unlinked: audio stays
    const re = ok(linkClips(un, [v!.id, a!.id], MEDIA))
    expect(items(re, 't_v1')[0]!.link).toBe(items(re, 't_a1')[0]!.link)
    expect(linkClips(un, [v!.id], MEDIA)).toMatchObject({ ok: false })
  })
  it('speed changes the length of linked clips; stills refuse speed; fades are clamped', () => {
    const doc = ok(addClip(fresh(), m(A), 0, MEDIA))
    const v = items(doc, 't_v1')[0]!
    const fast = ok(setClipProps(doc, v.id, { speed: 2 }, MEDIA))
    expect(items(fast, 't_v1').map(itemLen)).toEqual([5_000_000])
    expect(items(fast, 't_a1').map(itemLen)).toEqual([5_000_000])
    const still = ok(addClip(fresh(), m(D), 0, MEDIA))
    expect(setClipProps(still, items(still, 't_v1')[0]!.id, { speed: 2 }, MEDIA)).toMatchObject({ ok: false })
    const a = items(doc, 't_a1')[0]!
    const faded = ok(setClipProps(doc, a.id, { fade_in_us: 8_000_000, fade_out_us: 8_000_000, gain_db: 30 }, MEDIA))
    const fa = items(faded, 't_a1')[0] as AudioItem
    expect(fa.fade_in_us + fa.fade_out_us).toBeLessThanOrEqual(itemLen(fa))
    expect(fa.gain_db).toBe(24)
    const op = ok(setClipProps(doc, v.id, { opacity: 0.5, fit: 'cover' }, MEDIA))
    expect((items(op, 't_v1')[0] as VideoItem).opacity).toBe(0.5)
  })
  it('adds and removes tracks within the limits', () => {
    let doc = fresh()
    for (let i = 0; i < 7; i++) doc = ok(addTrack(doc, 'video'))
    expect(addTrack(doc, 'video')).toMatchObject({ ok: false })
    expect(doc.tracks[0]!.kind).toBe('video')
    const removable = doc.tracks[0]!.id
    expect(removeTrack(doc, removable).ok).toBe(true)
    expect(removeTrack(fresh(), 't_v1')).toMatchObject({ ok: false })          // the last video track
  })
  it('snaps to the nearest edge within the threshold', () => {
    const doc = ok(appendClip(ok(addClip(fresh(), m(B), 0, MEDIA)), m(B), MEDIA))
    const pts = snapPoints(doc, new Set([items(doc, 't_v1')[1]!.id]), 3_000_000)
    expect(snapDelta([6_100_000], pts, 200_000)).toEqual({ delta: -100_000, at: 6_000_000 })
    expect(snapDelta([6_500_000], pts, 200_000)).toBeNull()
  })
})

// ── fixtures for the Python side: every command result must pass the server ─

const SCENARIOS: Record<string, { description: string; run: () => Timeline }> = {
  add_linked: { description: 'addClip: a video with sound at 1.234567 s', run: () => ok(addClip(fresh(), m(A), 1_234_567, MEDIA)) },
  add_all_kinds: { description: 'addClip: video+audio, silent video, audio file, still image', run: () => {
    let d = ok(addClip(fresh(), m(A), 0, MEDIA)); d = ok(appendClip(d, m(B), MEDIA)); d = ok(addClip(d, m(C), 0, MEDIA)); return ok(appendClip(d, m(D), MEDIA))
  } },
  move_and_trim: { description: 'move a linked pair, then trim both edges', run: () => {
    let d = ok(addClip(fresh(), m(A), 0, MEDIA)); const id = items(d, 't_v1')[0]!.id
    d = ok(moveClips(d, [id], 2_500_000, MEDIA)); d = ok(trimClip(d, id, 'start', 3_000_000, MEDIA)); return ok(trimClip(d, id, 'end', 9_000_000, MEDIA))
  } },
  split_ripple: { description: 'split at 4 s, ripple-delete the left half', run: () => {
    let d = ok(addClip(fresh(), m(A), 0, MEDIA)); d = ok(splitAt(d, 4_000_000, [], MEDIA))
    return ok(rippleDelete(d, [items(d, 't_v1')[0]!.id], MEDIA))
  } },
  ntsc_split: { description: '29.97 fps: add, split at an off-grid time, speed 1.5 on the right half', run: () => {
    const d0 = fresh(); d0.settings.fps = { num: 30000, den: 1001 }
    let d = ok(addClip(d0, m(A), 0, MEDIA)); d = ok(splitAt(d, 3_210_987, [], MEDIA))
    return ok(setClipProps(d, items(d, 't_v1')[1]!.id, { speed: 1.5 }, MEDIA))
  } },
  tracks_and_props: { description: 'second video track, clip moved up, audio fades/gain, opacity', run: () => {
    let d = ok(addTrack(ok(addClip(fresh(), m(A), 0, MEDIA)), 'video'))
    const v = items(d, 't_v1')[0]!.id, a = items(d, 't_a1')[0]!.id
    d = ok(moveClips(d, [v], 0, MEDIA, -1))
    d = ok(setClipProps(d, a, { fade_in_us: 500_000, fade_out_us: 1_000_000, gain_db: -6 }, MEDIA))
    return ok(setClipProps(d, v, { opacity: 0.8 }, MEDIA))
  } },
  unlink_move: { description: 'unlink, then move only the picture', run: () => {
    let d = ok(addClip(fresh(), m(A), 0, MEDIA)); const v = items(d, 't_v1')[0]!.id
    d = ok(unlinkClips(d, [v], MEDIA)); return ok(moveClips(d, [v], 1_000_000, MEDIA))
  } },
  // M6 / S1
  m6_nudge_mixed: { description: '29.97 fps: nudge a linked pair and two captions +7 frames, then −1 s', run: () => {
    const d0 = fresh(); d0.settings.fps = { num: 30000, den: 1001 }
    let d = ok(addClip(d0, m(A), 2_000_000, MEDIA)); const v = items(d, 't_v1')[0]!.id
    const c = d.tracks.find((t) => t.kind === 'caption')!
    if (c.kind === 'caption') c.cues = [{ id: 'q_1', start_us: 2_002_000, end_us: 4_004_000, text: 'Hello' },
      { id: 'q_2', start_us: 5_005_000, end_us: 7_007_000, text: 'World' }]
    for (let i = 0; i < 7; i++) d = ok(nudge(d, [v, 'q_1', 'q_2'], { frames: 1 }, MEDIA))
    return ok(nudge(d, [v, 'q_1', 'q_2'], { seconds: -1 }, MEDIA))
  } },
  m6_item_times: { description: 'time fields: start 3.5 s, in 1.25 s, out 8 s on a linked pair; a still image 2 s long', run: () => {
    let d = ok(addClip(fresh(), m(A), 0, MEDIA)); const v = items(d, 't_v1')[0]!.id
    d = ok(setItemTimes(d, v, { start_us: 3_500_000 }, MEDIA))
    d = ok(setItemTimes(d, v, { in_us: 1_250_000 }, MEDIA))
    d = ok(setItemTimes(d, v, { out_us: 8_000_000 }, MEDIA))
    d = ok(appendClip(d, m(D), MEDIA))
    return ok(setItemTimes(d, items(d, 't_v1')[1]!.id, { out_us: 2_000_000 }, MEDIA))
  } },
  m6_tracks: { description: 'track management: add a video track, move it down, rename both, swap the audio tracks, set roles', run: () => {
    let d = ok(addTrack(ok(addClip(fresh(), m(A), 0, MEDIA)), 'video'))
    const top = d.tracks[0]!.id
    d = ok(moveTrack(d, top, 1))
    d = ok(renameTrack(d, top, '  Titles ‮ '))
    d = ok(renameTrack(d, 't_v1', 'Main picture'))
    const audio = d.tracks.filter((t) => t.kind === 'audio').map((t) => t.id)
    d = ok(moveTrack(d, audio[1]!, -1))
    return ok(setTrackRole(d, audio[0]!, 'effects'))
  } },
}

describe('command results written for the server to validate', () => {
  for (const [name, sc] of Object.entries(SCENARIOS)) {
    it(name, () => {
      const after = sc.run()
      expect(check(after, MEDIA)).toBeNull()
      const file = join(CMD, `${name}.json`)
      const body = { description: sc.description, media: base.media, after, duration_us: sequenceDurationUs(after) }
      if (process.env.UPDATE_FIXTURES === '1') {
        writeFileSync(file, `${JSON.stringify(body, null, 2)}\n`)
      } else {
        const stored = JSON.parse(readFileSync(file, 'utf-8')) as typeof body
        expect(after).toEqual(stored.after)
        expect(sequenceDurationUs(after)).toBe(stored.duration_us)
      }
    })
  }
})
