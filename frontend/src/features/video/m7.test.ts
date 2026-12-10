import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { AudioItem, Timeline, VideoItem } from '../../types/video'
import {
  type EditResult, type Item, type MediaInfo, LOOK_TYPES, TRANSITION_TYPES, check, clipBefore, findItem, maxTransitionFrames,
  setTransition, setVisual, swapMedia,
} from './commands'

// M7 (PHASE3_PLAN §4.2, §4.3): transitions (with the linked crossfade), the
// picture controls and "Use the stabilised version". The lists must match the
// server's allow-lists exactly (timeline.TRANSITIONS / LOOKS).

const FIX = fileURLToPath(new URL('../../../../tests/fixtures/timeline/commands/', import.meta.url))
const ROOT = fileURLToPath(new URL('../../../../', import.meta.url))
const base = JSON.parse(readFileSync(join(FIX, 'base.json'), 'utf-8')) as { media: Record<string, Omit<MediaInfo, 'id'>>; timeline: Timeline }
const A = 'a'.repeat(32), B = 'b'.repeat(32), S = 'e'.repeat(32), N = 'f'.repeat(32)
const MEDIA = new Map<string, MediaInfo>(Object.entries(base.media).map(([id, m]) => [id, { id, ...m }]))
MEDIA.set(S, { id: S, media_type: 'video', duration_us: 10_000_000, has_video: true, has_audio: true, filename: 'interview (stabilised).mp4' })
MEDIA.set(N, { id: N, media_type: 'video', duration_us: 10_000_000, has_video: true, has_audio: false, filename: 'silent.mp4' })

const vid = (id: string, mid: string, start: number, inn: number, out: number, link: string | null = null): VideoItem => ({
  id, media_id: mid, link, start_us: start, in_us: inn, out_us: out, speed: 1, effects: [], transition_in: null, fit: 'contain',
  transform: { scale: 1, x: 0, y: 0, rotate: 0 }, crop: { l: 0, t: 0, r: 0, b: 0 }, opacity: 1,
})
const aud = (id: string, mid: string, start: number, inn: number, out: number, link: string | null = null): AudioItem => ({
  id, media_id: mid, link, start_us: start, in_us: inn, out_us: out, speed: 1, effects: [], transition_in: null, gain_db: 0, muted: false,
  fade_in_us: 0, fade_out_us: 0,
})

/** Two interview clips cut together at 2 s (linked picture + sound), then B-roll at 5 s after a gap. */
function doc(): Timeline {
  const d = structuredClone(base.timeline)
  const v = d.tracks.find((t) => t.id === 't_v1') as { items: Item[] }
  const a = d.tracks.find((t) => t.id === 't_a1') as { items: Item[] }
  v.items.push(vid('c_1', A, 0, 0, 2_000_000, 'l_1'), vid('c_2', A, 2_000_000, 4_000_000, 6_000_000, 'l_2'), vid('c_3', B, 7_000_000, 0, 1_000_000))
  a.items.push(aud('c_1a', A, 0, 0, 2_000_000, 'l_1'), aud('c_2a', A, 2_000_000, 4_000_000, 6_000_000, 'l_2'))
  return d
}
function ok(r: EditResult): Timeline {
  if (!r.ok) throw new Error(`expected success, got: ${r.error}`)
  return r.doc
}
const item = (d: Timeline, id: string) => findItem(d, id)!.item

describe('allow-lists match the server', () => {
  const py = readFileSync(join(ROOT, 'studio_api/video/timeline.py'), 'utf-8')
  const tuple = (name: string) => [...py.match(new RegExp(`^${name} = \\(([^)]*)\\)`, 'm'))![1]!.matchAll(/"([^"]+)"/g)].map((m) => m[1])
  it('transitions', () => { expect(TRANSITION_TYPES.map((t) => t.id).sort()).toEqual(tuple('TRANSITIONS').sort()) })
  it('looks', () => { expect(LOOK_TYPES.map((t) => t.id).sort()).toEqual(tuple('LOOKS').sort()) })
})

describe('transitions', () => {
  it('only sit on a cut', () => {
    const d = doc()
    expect(clipBefore(d, 'c_2')?.id).toBe('c_1')
    expect(clipBefore(d, 'c_3')).toBeNull()                       // after a gap
    expect(maxTransitionFrames(d, 'c_3')).toBe(0)
    const r = setTransition(d, 'c_3', { type: 'fade', frames: 10 }, MEDIA)
    expect(r.ok).toBe(false)
  })

  it('set the picture transition and a matching crossfade on the linked sound', () => {
    const d = ok(setTransition(doc(), 'c_2', { type: 'wipeleft', frames: 15 }, MEDIA))
    expect(item(d, 'c_2').transition_in).toEqual({ type: 'wipeleft', duration_us: 500_000 })
    expect(item(d, 'c_2a').transition_in).toEqual({ type: 'crossfade', duration_us: 500_000 })
    expect(check(d, MEDIA)).toBeNull()
    const off = ok(setTransition(d, 'c_2', null, MEDIA))
    expect(item(off, 'c_2').transition_in).toBeNull()
    expect(item(off, 'c_2a').transition_in).toBeNull()
  })

  it('are limited by the clips around the cut (L before, R after)', () => {
    const d = doc()
    // c_1 and c_2 are 60 frames each: L = ⌊d/2⌋ ≤ 60, R = d − L ≤ 60 → d ≤ 120 frames (and at most 10 s)
    expect(maxTransitionFrames(d, 'c_2')).toBe(120)
    expect(setTransition(d, 'c_2', { type: 'fade', frames: 121 }, MEDIA).ok).toBe(false)
    expect(setTransition(d, 'c_2', { type: 'fade', frames: 0 }, MEDIA).ok).toBe(false)
    expect(setTransition(d, 'c_2', { type: 'nope', frames: 10 }, MEDIA).ok).toBe(false)
    const short = doc()
    ;(item(short, 'c_1') as VideoItem).out_us = 200_000          // 6 frames before the cut
    ;(item(short, 'c_1') as VideoItem).start_us = 1_800_000
    ;(item(short, 'c_1a') as AudioItem).out_us = 200_000
    ;(item(short, 'c_1a') as AudioItem).start_us = 1_800_000
    expect(maxTransitionFrames(short, 'c_2')).toBe(13)            // L = 6 → d ≤ 13
  })

  it('are refused on a locked track and leave the document unchanged', () => {
    const d = doc()
    ;(d.tracks.find((t) => t.id === 't_a1') as { locked: boolean }).locked = true
    const r = setTransition(d, 'c_2', { type: 'fade', frames: 10 }, MEDIA)
    expect(r.ok).toBe(false)
    expect(item(d, 'c_2').transition_in).toBeNull()
  })
})

describe('picture controls', () => {
  it('set transform, crop, look and colour within the server limits', () => {
    let d = ok(setVisual(doc(), 'c_1', { transform: { scale: 20, x: 0.25, rotate: 90 } }, MEDIA))
    expect((item(d, 'c_1') as VideoItem).transform).toEqual({ scale: 10, x: 0.25, y: 0, rotate: 90 })
    d = ok(setVisual(d, 'c_1', { crop: { l: 0.1, r: 0.9 } }, MEDIA))
    expect((item(d, 'c_1') as VideoItem).crop).toEqual({ l: 0.1, t: 0, r: 0.45, b: 0 })
    d = ok(setVisual(d, 'c_1', { look: 'bw' }, MEDIA))
    d = ok(setVisual(d, 'c_1', { color: { brightness: 0.1, contrast: 1.2, saturation: 1 } }, MEDIA))
    expect(item(d, 'c_1').effects).toEqual([{ op: 'look', params: { preset: 'bw' } },
      { op: 'color', params: { brightness: 0.1, contrast: 1.2, saturation: 1 } }])
    d = ok(setVisual(d, 'c_1', { look: null }, MEDIA))               // the colour stays
    expect(item(d, 'c_1').effects.map((e) => e.op)).toEqual(['color'])
    d = ok(setVisual(d, 'c_1', { color: { brightness: 0, contrast: 1, saturation: 1 } }, MEDIA))
    expect(item(d, 'c_1').effects).toEqual([])                       // neutral colour is no effect
    expect(setVisual(d, 'c_1', { look: 'sepia' }, MEDIA).ok).toBe(false)
    expect(setVisual(d, 'c_1a', { look: 'bw' }, MEDIA).ok).toBe(false)   // a sound clip has no picture
  })
})

describe('use the stabilised version', () => {
  it('swaps the clip and its linked sound to the new file, times unchanged', () => {
    const d = ok(swapMedia(doc(), 'c_2', S, MEDIA))
    expect(item(d, 'c_2').media_id).toBe(S)
    expect(item(d, 'c_2a').media_id).toBe(S)
    expect([item(d, 'c_2').in_us, item(d, 'c_2').out_us, item(d, 'c_2').start_us]).toEqual([4_000_000, 6_000_000, 2_000_000])
    expect(item(d, 'c_1').media_id).toBe(A)                          // other clips of the file are left alone
  })
  it('is refused when the new file has no sound for the linked clip, or is unknown', () => {
    expect(swapMedia(doc(), 'c_2', N, MEDIA).ok).toBe(false)
    expect(swapMedia(doc(), 'c_2', '9'.repeat(32), MEDIA).ok).toBe(false)
  })
})
