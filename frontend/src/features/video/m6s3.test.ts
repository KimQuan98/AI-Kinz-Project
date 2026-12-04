// M6 S3: loops, ducking and the audio commands (PHASE3_M6_PLAN §5.3, §6.3, §7.1, §10.4).
// The shared fixtures in tests/fixtures/loop and tests/fixtures/duck were
// computed by the Python implementation; the TypeScript twins must give
// identical results. Loop edits are also checked against the §5.3 formula on
// every sample, independently of the files.
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { AudioItem, AudioTrack, Timeline } from '../../types/video'
import {
  type MediaInfo, check, findItem, itemEnd, linkClips, loopToFill, moveClips, removeLoop, rippleDelete, setClipProps, setItemDenoise,
  setItemLoop, setMaster, setTrackDuck, splitAt, trimClip,
} from './commands'
import * as loops from './loops'
import { type Analyses, duckEnvelope, envelopeSteps, stepAt } from './duck'
import { timeOf } from './time'

const ROOT = fileURLToPath(new URL('../../../../tests/fixtures/', import.meta.url))
const R = 48000
const read = <T,>(p: string) => JSON.parse(readFileSync(p, 'utf-8')) as T

// ── loop helpers: the same dispatcher as tools/make_s3_fixtures.apply_op ───

type Op = { kind: string; start_n?: number; d?: number; at?: number; a?: number; b?: number; end_us?: number }
function applyOp(it: AudioItem, op: Op): [AudioItem[], number[]] {
  if (op.kind === 'loop_to_fill') return [[loops.loopToFillItem(it, op.end_us!, R)], [loops.nOf(it.start_us, R)]]
  const p = loops.params(it, R)
  switch (op.kind) {
    case 'move': return [[loops.loopMove(it, op.start_n!, R)], [p.S]]
    case 'trim_end': return [[loops.loopTrimEnd(it, op.d!, R)], [p.S]]
    case 'trim_start': return [[loops.loopTrimStart(it, op.d!, R)], [p.S + op.d!]]
    case 'split': return [loops.loopSplit(it, op.at!, R), [p.S, op.at!]]
    case 'lift': case 'ripple': {
      const pcs = op.kind === 'lift' ? loops.loopLiftRange(it, op.a!, op.b!, R) : loops.loopRippleRange(it, op.a!, op.b!, R)
      return [pcs, [...(op.a! > p.S ? [p.S] : []), ...(op.b! < p.S + p.L ? [op.b!] : [])]]
    }
    case 'remove_loop': return [[loops.removeLoopItem(it, R)], [p.S]]
    case 'piece': return [[loops.loopPiece(it, op.a!, op.b!, R)], [op.a!]]
  }
  throw new Error(op.kind)
}

/** Source sample heard at timeline sample S + k (params computed once per item). */
function srcFn(it: AudioItem): (k: number) => number {
  if (it.loop) { const p = loops.params(it, R); return (k) => loops.sourceIndex(p, k) }
  const i0 = loops.nOf(it.in_us, R)
  return (k) => i0 + k
}

function expectSameSound(orig: AudioItem, pieces: AudioItem[], origins: number[]) {
  const S0 = loops.nOf(orig.start_us, R)
  pieces.forEach((piece, i) => {
    let L = loops.nOf(itemEnd(piece) - piece.start_us, R)
    if (!orig.loop) L = Math.min(L, loops.nOf(itemEnd(orig), R) - origins[i]!)
    expect(L).toBeGreaterThan(0)
    const got = srcFn(piece), want = srcFn(orig), off = origins[i]! - S0
    for (let k = 0; k < L; k++) {
      if (got(k) !== want(off + k)) throw new Error(`${piece.id}: mismatch at sample ${k}`)
    }
  })
}

describe('loop fixtures (shared with pytest)', () => {
  const dir = join(ROOT, 'loop')
  const files = readdirSync(dir).filter((f) => f.startsWith('edit_')).sort()
  it('finds them', () => { expect(files.length).toBeGreaterThanOrEqual(16) })
  for (const f of files) {
    it(f, () => {
      const fx = read<{ item: AudioItem; op: Op; expect: { items?: AudioItem[]; origins?: number[]; error?: string } }>(join(dir, f))
      if (fx.expect.error) { expect(() => applyOp(structuredClone(fx.item), fx.op)).toThrow(); return }
      const [items, origins] = applyOp(structuredClone(fx.item), fx.op)
      expect(items).toEqual(fx.expect.items)
      expect(origins).toEqual(fx.expect.origins)
      expectSameSound(fx.item, items, origins)
    })
  }
  for (const name of ['segments_all', 'segments_visible']) {
    it(name, () => {
      const fx = read<{ item: AudioItem; op: { a_us: number; b_us: number }; expect: { segments: unknown[]; boundaries: number[] } }>(join(dir, `${name}.json`))
      expect(loops.loopSegments(fx.item, fx.op.a_us, fx.op.b_us, R)).toEqual(fx.expect.segments)
      expect(loops.loopBoundaries(fx.item, R)).toEqual(fx.expect.boundaries)
    })
  }
  it('30000/1001: 100 alternating splits and trims do not drift', () => {
    const fps = { num: 30000, den: 1001 }
    const orig = read<{ item: AudioItem }>(join(dir, 'edit_move.json')).item
    const big: AudioItem = { ...orig, loop: { length_us: 600_000_000, phase_us: 1_234_567 } }
    loops.normalise(big, R)
    const S0 = loops.nOf(big.start_us, R)
    const pieces: [AudioItem, number][] = [[big, S0]]
    let frame = 37
    for (let i = 0; i < 100; i++) {
      const [piece, origin] = pieces[pieces.length - 1]!
      const p = loops.params(piece, R)
      frame += 41
      const at = loops.nOf(timeOf(frame, fps), R)
      if (!(p.S < at && at < p.S + p.L)) continue
      if (i % 2 === 0) {
        const [l, r] = loops.loopSplit(piece, at, R)
        pieces[pieces.length - 1] = [l, origin]
        pieces.push([r, origin + (at - p.S)])
      } else {
        pieces[pieces.length - 1] = [loops.loopTrimStart(piece, at - p.S, R), origin + (at - p.S)]
      }
    }
    expect(pieces.length).toBeGreaterThan(40)
    for (const [piece, origin] of pieces) expectSameSound(big, [piece], [origin])
  })
  it('loopPosition gives the pass and the wrap time', () => {
    const it0 = read<{ item: AudioItem }>(join(dir, 'edit_move.json')).item
    const p = loops.params(it0, R)
    const pos = loops.loopPosition(it0, loops.tOf(p.S + (p.B - p.phi) + 10, R), R)
    expect(pos.pass).toBe(1)
    expect(pos.sourceS).toBeCloseTo((p.I + 10) / R, 9)
    expect(pos.nextWrapUs).toBe(loops.tOf(p.S + 2 * p.B - p.phi, R))
  })
})

// ── ducking fixtures ───────────────────────────────────────────────────────

describe('duck fixtures: TypeScript equals Python', () => {
  const dir = join(ROOT, 'duck')
  const files = readdirSync(dir).filter((f) => f.endsWith('.json')).sort()
  it('finds them', () => { expect(files.length).toBeGreaterThanOrEqual(26) })
  for (const f of files) {
    it(f, () => {
      const fx = read<{ timeline: Timeline; analyses: Analyses; expect: unknown }>(join(dir, f))
      expect(duckEnvelope(fx.timeline, fx.analyses)).toEqual(fx.expect)
    })
  }
  it('stepAt holds the value between steps', () => {
    const steps = envelopeSteps([[0, 0], [480, -12], [960, -12], [1440, 0]], R)
    expect(stepAt(steps, -1)).toBe(0)
    expect(stepAt(steps, 700)).toBe(-12)          // envelopeSteps works in samples
  })
})

// ── commands ───────────────────────────────────────────────────────────────

const MUS = 'e'.repeat(32), VID = 'a'.repeat(32)
const MEDIA = new Map<string, MediaInfo>([
  [MUS, { id: MUS, media_type: 'audio', duration_us: 120_000_000, has_video: false, has_audio: true, filename: 'music.wav', audio_channels: 2 }],
  [VID, { id: VID, media_type: 'video', duration_us: 60_000_000, has_video: true, has_audio: true, filename: 'v.mp4', audio_channels: 2 }],
])

function baseDoc(): Timeline {
  const a = (id: string, start: number, inn: number, out: number, extra: Partial<AudioItem> = {}): AudioItem => ({
    id, media_id: MUS, link: null, start_us: start, in_us: inn, out_us: out, speed: 1, effects: [], transition_in: null,
    gain_db: 0, muted: false, fade_in_us: 0, fade_out_us: 0, ...extra })
  return {
    schema: 1, settings: { width: 1920, height: 1080, fps: { num: 30, den: 1 }, sample_rate: 48000, background: '#000000' },
    tracks: [
      { id: 't_v1', kind: 'video', name: 'Video 1', hidden: false, locked: false, items: [
        { id: 'c_v', media_id: VID, link: null, start_us: 0, in_us: 0, out_us: 20_000_000, speed: 1, effects: [], transition_in: null,
          fit: 'contain', transform: { scale: 1, x: 0, y: 0, rotate: 0 }, crop: { l: 0, t: 0, r: 0, b: 0 }, opacity: 1 }] },
      { id: 't_a1', kind: 'audio', name: 'Dialogue', role: 'dialogue', gain_db: 0, muted: false, solo: false, locked: false, duck: null, items: [] },
      { id: 't_a2', kind: 'audio', name: 'Music', role: 'music', gain_db: 0, muted: false, solo: false, locked: false, duck: null,
        items: [a('c_m', 1_000_000, 3_000_000, 6_000_000)] },
      { id: 't_c1', kind: 'caption', name: 'Captions', language: 'en', hidden: false, locked: false, style: {}, cues: [] },
    ],
    markers: [], master: { gain_db: 0, loudness_target: 'off', limiter: true },
  }
}
const ok = (r: ReturnType<typeof moveClips>) => { if (!r.ok) throw new Error(r.error); return r.doc }
const music = (d: Timeline, id = 'c_m') => findItem(d, id)!.item as AudioItem

describe('loop commands', () => {
  it('Loop to fill reaches the end of the picture and says how many times it plays', () => {
    const r = loopToFill(baseDoc(), 'c_m', MEDIA)
    expect(r.ok).toBe(true)
    if (!r.ok) return
    const m = music(r.doc)
    expect(itemEnd(m)).toBe(20_000_000)
    expect(m.loop!.phase_us).toBe(0)
    expect(r.note).toMatch(/plays 6\.3 times/)
    expect(check(r.doc, MEDIA)).toBeNull()
  })
  it('move keeps the phase; trims and splits follow loopPiece', () => {
    let d = ok(setItemLoop(baseDoc(), 'c_m', { length_us: 10_000_000, phase_us: 1_000_000 }, MEDIA))
    const before = structuredClone(music(d))
    d = ok(moveClips(d, ['c_m'], 2_000_000, MEDIA))
    expect(music(d).loop).toEqual(before.loop)
    expect(music(d).start_us).toBe(3_000_000)
    const moved = structuredClone(music(d))
    d = ok(trimClip(d, 'c_m', 'start', 2_000_000, MEDIA))           // extend to the left by 1 s: φ wraps back
    expect(music(d).start_us).toBe(2_000_000)
    expectSameSound(moved, [music(d)], [loops.nOf(2_000_000, R)])
    const trimmed = structuredClone(music(d))
    d = ok(splitAt(d, 6_500_000, ['c_m'], MEDIA))
    const t = d.tracks.find((x) => x.id === 't_a2') as AudioTrack
    expect(t.items).toHaveLength(2)
    expectSameSound(trimmed, t.items, [loops.nOf(2_000_000, R), loops.nOf(6_500_000, R)])
    d = ok(trimClip(d, t.items[1]!.id, 'end', 30_000_000, MEDIA))   // extending a loop plays more passes
    expect(itemEnd((d.tracks.find((x) => x.id === 't_a2') as AudioTrack).items[1]!)).toBe(30_000_000)
  })
  it('ripple delete of a looped clip closes its whole extent', () => {
    let d = baseDoc()
    ;(d.tracks[2] as AudioTrack).items.push({ ...music(d), id: 'c_n', start_us: 30_000_000, loop: null })
    d = ok(setItemLoop(d, 'c_m', { length_us: 10_000_000, phase_us: 0 }, MEDIA))
    d = ok(rippleDelete(d, ['c_m'], MEDIA))
    expect(music(d, 'c_n').start_us).toBe(20_000_000)
  })
  it('Remove loop: allowed for one partial pass, refused otherwise', () => {
    const d = ok(setItemLoop(baseDoc(), 'c_m', { length_us: 2_000_000, phase_us: 500_000 }, MEDIA))
    const r = removeLoop(d, 'c_m', MEDIA)
    expect(r.ok).toBe(true)
    if (r.ok) {
      const m = music(r.doc)
      expect(m.loop).toBeUndefined()
      expect([m.in_us, m.out_us]).toEqual([3_500_000, 5_500_000])
    }
    const d2 = ok(setItemLoop(baseDoc(), 'c_m', { length_us: 9_000_000, phase_us: 500_000 }, MEDIA))
    const r2 = removeLoop(d2, 'c_m', MEDIA)
    expect(r2.ok).toBe(false)
    if (!r2.ok) expect(r2.error).toMatch(/change the sound/)
  })
  it('refuses speed changes, links, short bodies and phase ≥ body', () => {
    const d = ok(setItemLoop(baseDoc(), 'c_m', { length_us: 9_000_000, phase_us: 0 }, MEDIA))
    expect(setClipProps(d, 'c_m', { speed: 2 }, MEDIA).ok).toBe(false)
    expect(setItemLoop(baseDoc(), 'c_m', { length_us: 9_000_000, phase_us: 3_000_000 }, MEDIA).ok).toBe(false)
    const short = baseDoc()
    music(short).out_us = 3_900_000
    expect(setItemLoop(short, 'c_m', { length_us: 9_000_000, phase_us: 0 }, MEDIA).ok).toBe(false)
    const linked = baseDoc()
    ;(linked.tracks[1] as AudioTrack).items.push({ ...music(linked), id: 'c_d', media_id: VID, start_us: 0, in_us: 0, out_us: 20_000_000 })
    const l = ok(linkClips(linked, ['c_v', 'c_d'], MEDIA))
    expect(setItemLoop(l, 'c_d', { length_us: 30_000_000, phase_us: 0 }, MEDIA).ok).toBe(false)
  })
  it('the 512 MiB budget is checked with the file’s channels (unknown = 2)', () => {
    const d = baseDoc()
    const bigMedia = new Map(MEDIA)
    bigMedia.set(MUS, { ...MEDIA.get(MUS)!, duration_us: 700_000_000, audio_channels: 2 })
    const t = d.tracks[2] as AudioTrack
    t.items = [0, 1, 2].map((i) => ({ ...music(d), id: `c_${i}`, start_us: i * 2_000_000, in_us: 0, out_us: 600_000_000, loop: { length_us: 1_000_000, phase_us: 0 } }))
    expect(check(d, bigMedia)).toMatch(/too much memory \(659\.2 MiB of 512 MiB\)/)
    t.items = t.items.slice(0, 2)
    expect(check(d, bigMedia)).toBeNull()
  })
})

describe('mixer commands', () => {
  it('denoise is one effect, replaced or removed', () => {
    let d = ok(setItemDenoise(baseDoc(), 'c_m', { method: 'anlmdn', strength: 99 }, MEDIA))
    expect(music(d).effects).toEqual([{ op: 'denoise', params: { method: 'anlmdn', strength: 30 } }])
    d = ok(setItemDenoise(d, 'c_m', { method: 'afftdn', strength: 12 }, MEDIA))
    expect(music(d).effects).toEqual([{ op: 'denoise', params: { method: 'afftdn', strength: 12 } }])
    d = ok(setItemDenoise(d, 'c_m', null, MEDIA))
    expect(music(d).effects).toEqual([])
  })
  it('ducking: ranges clamped, never under its own role', () => {
    const r = setTrackDuck(baseDoc(), 't_a2', { under: 'dialogue', amount_db: 99, attack_ms: 0, release_ms: 99_999 })
    expect(r.ok && (r.doc.tracks[2] as AudioTrack).duck).toEqual({ under: 'dialogue', amount_db: 40, attack_ms: 1, release_ms: 5000 })
    expect(setTrackDuck(baseDoc(), 't_a2', { under: 'music', amount_db: 12, attack_ms: 20, release_ms: 400 }).ok).toBe(false)
    const off = setTrackDuck(baseDoc(), 't_a2', null)
    expect(off.ok && (off.doc.tracks[2] as AudioTrack).duck).toBeNull()
  })
  it('master gain, loudness target and limiter', () => {
    const r = setMaster(baseDoc(), { gain_db: 50, loudness_target: '-16', limiter: false })
    expect(r.ok && r.doc.master).toEqual({ gain_db: 12, loudness_target: '-16', limiter: false })
    expect(setMaster(baseDoc(), { loudness_target: '-99' as never }).ok).toBe(false)
  })
})
