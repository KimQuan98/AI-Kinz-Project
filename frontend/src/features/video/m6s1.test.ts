// M6 / S1: keyboard nudges, exact clip times, track management, box selection,
// the key map, J/K/L, roving focus, accessible names, time fields, undo
// grouping and the focus-ring CSS rules (PHASE3_M6_PLAN §7.1, §8, §10.4).
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AudioTrack, CaptionTrack, Timeline } from '../../types/video'
import {
  type EditResult, type Item, type MediaInfo, addClip, addTrack, allSelectable, appendClip, boxSelect, check, cleanName, findItem,
  itemEnd, moveTrack, nudge, renameTrack, setItemTimes, setTrackProps, setTrackRole, splitAt, unlinkClips,
} from './commands'
import { clipName, cueName, moveFocus, rovingStops, selectionText } from './a11y'
import {
  GESTURES, KEYMAP, KEY_CONDITIONS, KEY_GROUPS, KEY_NOTES, RESERVED, duplicateBindings, helpRows, matchKey, nextShuttle,
  reservedBindings, shortcutHint,
} from './keymap'
import { mergesWith } from './history'
import { frameOf, parseTime, timeOf, timecode } from './time'

const CMD = fileURLToPath(new URL('../../../../tests/fixtures/timeline/commands/', import.meta.url))
const base = JSON.parse(readFileSync(join(CMD, 'base.json'), 'utf-8')) as { media: Record<string, Omit<MediaInfo, 'id'>>; timeline: Timeline }
const MEDIA = new Map<string, MediaInfo>(Object.entries(base.media).map(([id, m]) => [id, { id, ...m }]))
const A = 'a'.repeat(32), B = 'b'.repeat(32), D = 'd'.repeat(32)
const m = (id: string) => MEDIA.get(id)!
const fresh = () => structuredClone(base.timeline)
const ok = (r: EditResult): Timeline => { if (!r.ok) throw new Error(`expected success, got: ${r.error}`); return r.doc }
const err = (r: EditResult): string => { if (r.ok) throw new Error('expected a refusal'); return r.error }
const items = (doc: Timeline, trackId: string) => (doc.tracks.find((t) => t.id === trackId) as { items: Item[] }).items
const caps = (doc: Timeline) => doc.tracks.find((t) => t.kind === 'caption') as CaptionTrack
const key = (k: string, o: Partial<{ ctrl: boolean; shift: boolean; alt: boolean; meta: boolean }> = {}) =>
  ({ key: k, ctrlKey: !!o.ctrl, metaKey: !!o.meta, shiftKey: !!o.shift, altKey: !!o.alt })

let seed = 0
beforeEach(() => { seed = 0; vi.spyOn(Math, 'random').mockImplementation(() => ((seed = (seed * 9301 + 49297) % 233280) / 233280)) })
afterEach(() => { vi.restoreAllMocks() })

/** Interview (linked picture + sound) at 0 s, b-roll at 12 s, and two captions. */
function scene(): Timeline {
  let d = ok(addClip(fresh(), m(A), 0, MEDIA))
  d = ok(addClip(d, m(B), 12_000_000, MEDIA))
  caps(d).cues = [{ id: 'q_1', start_us: 1_000_000, end_us: 3_000_000, text: 'Hello' },
    { id: 'q_2', start_us: 4_000_000, end_us: 6_000_000, text: 'World' }]
  return d
}

describe('nudge', () => {
  it('moves a clip one frame and its linked partner with it (30 fps)', () => {
    const d = scene()
    const v = items(d, 't_v1')[0]!.id, a = items(d, 't_a1')[0]!.id
    const r = ok(nudge(d, [v], { frames: 1 }, MEDIA))
    expect(findItem(r, v)!.item.start_us).toBe(33_334)
    expect(findItem(r, a)!.item.start_us).toBe(33_334)
  })
  it('moves by one second, and back by one frame', () => {
    const d = scene()
    const v = items(d, 't_v1')[1]!.id
    expect(findItem(ok(nudge(d, [v], { seconds: 1 }, MEDIA)), v)!.item.start_us).toBe(13_000_000)
    expect(findItem(ok(nudge(d, [v], { frames: -1 }, MEDIA)), v)!.item.start_us).toBe(timeOf(frameOf(12_000_000, d.settings.fps) - 1, d.settings.fps))
  })
  it('moves captions, and clips and captions together by one delta', () => {
    const d = scene()
    const r = ok(nudge(d, ['q_1'], { frames: 3 }, MEDIA))
    expect(caps(r).cues[0]).toMatchObject({ start_us: 1_100_000, end_us: 3_100_000 })
    const v = items(d, 't_v1')[1]!.id
    const mixed = ok(nudge(d, [v, 'q_2'], { seconds: -1 }, MEDIA))
    expect(findItem(mixed, v)!.item.start_us).toBe(11_000_000)
    expect(caps(mixed).cues[1]).toMatchObject({ start_us: 3_000_000, end_us: 5_000_000 })
  })
  it('stays exactly on the 30000/1001 grid after many steps', () => {
    const d0 = fresh(); d0.settings.fps = { num: 30000, den: 1001 }
    let d = ok(addClip(d0, m(B), 0, MEDIA))
    const id = items(d, 't_v1')[0]!.id
    for (let i = 0; i < 100; i++) d = ok(nudge(d, [id], { frames: 1 }, MEDIA))
    for (let i = 0; i < 37; i++) d = ok(nudge(d, [id], { frames: -1 }, MEDIA))
    expect(findItem(d, id)!.item.start_us).toBe(timeOf(63, d.settings.fps))
    d = ok(nudge(d, [id], { seconds: 1 }, MEDIA))
    const s = findItem(d, id)!.item.start_us
    expect(timeOf(frameOf(s, d.settings.fps), d.settings.fps)).toBe(s)
  })
  it('refuses atomically: overlap, before the start, nothing selected', () => {
    const d = scene()
    const [v0, v1] = items(d, 't_v1').map((i) => i.id) as [string, string]
    expect(err(nudge(d, [v1], { seconds: -3 }, MEDIA))).toMatch(/overlap/)
    expect(err(nudge(d, [v0, 'q_1'], { frames: -1 }, MEDIA))).toMatch(/before the start/)
    expect(err(nudge(d, ['q_2'], { seconds: -2 }, MEDIA))).toMatch(/overlap/)
    expect(err(nudge(d, [], { frames: 1 }, MEDIA))).toMatch(/Select/)
    // Refused as a whole: the clip that could move did not.
    expect(err(nudge(d, [v1, 'q_2'], { seconds: -2 }, MEDIA))).toMatch(/overlap/)
  })
  it('refuses when a clip, a linked partner or a caption track is locked', () => {
    let d = scene()
    const v = items(d, 't_v1')[0]!.id
    d = setTrackProps(d, 't_a1', { locked: true })
    expect(err(nudge(d, [v], { frames: 1 }, MEDIA))).toMatch(/locked, and a linked clip/)
    expect(err(nudge(d, [items(d, 't_a1')[0]!.id], { frames: 1 }, MEDIA))).toMatch(/is locked/)
    const c = setTrackProps(scene(), caps(scene()).id, { locked: true })
    expect(err(nudge(c, ['q_1'], { frames: 1 }, MEDIA))).toMatch(/is locked/)
    // An unlinked picture moves on its own while its old partner's track is locked.
    const s0 = scene(), v0 = items(s0, 't_v1')[0]!.id
    const u = setTrackProps(ok(unlinkClips(s0, [v0], MEDIA)), 't_a1', { locked: true })
    expect(nudge(u, [v0], { frames: 1 }, MEDIA).ok).toBe(true)
  })
  it('groups consecutive nudges of one selection into one undo step within 1 s', () => {
    expect(mergesWith(null, 'nudge:a', 0)).toBe(false)
    expect(mergesWith({ group: 'nudge:a', at: 0 }, 'nudge:a', 900)).toBe(true)
    expect(mergesWith({ group: 'nudge:a', at: 0 }, 'nudge:a', 1001)).toBe(false)
    expect(mergesWith({ group: 'nudge:a', at: 0 }, 'nudge:b', 10)).toBe(false)
    expect(mergesWith({ group: null, at: 0 }, undefined, 10)).toBe(false)
  })
})

describe('setItemTimes (Clip inspector time fields)', () => {
  it('start moves the linked pair and keeps the length', () => {
    const d = scene()
    const v = items(d, 't_v1')[0]!.id, a = items(d, 't_a1')[0]!.id
    const r = ok(setItemTimes(d, v, { start_us: 2_000_000 }, MEDIA))
    expect(findItem(r, v)!.item).toMatchObject({ start_us: 2_000_000, in_us: 0, out_us: 10_000_000 })
    expect(findItem(r, a)!.item.start_us).toBe(2_000_000)
  })
  it('keeps the selection as it is (the inspector, and the focus in its field, stay)', () => {
    const d = scene()
    const v = items(d, 't_v1')[0]!.id
    for (const t of [{ start_us: 2_000_000 }, { out_us: 8_000_000 }, { in_us: 1_000_000 }]) {
      const r = setItemTimes(d, v, t, MEDIA)
      expect(r.ok && r.select).toBeUndefined()
    }
  })
  it('in and out change the length and keep the start; both clips of a pair change', () => {
    const d = scene()
    const v = items(d, 't_v1')[0]!.id, a = items(d, 't_a1')[0]!.id
    let r = ok(setItemTimes(d, v, { in_us: 1_500_000 }, MEDIA))
    expect(findItem(r, v)!.item).toMatchObject({ start_us: 0, in_us: 1_500_000 })
    expect(findItem(r, a)!.item.in_us).toBe(1_500_000)
    r = ok(setItemTimes(r, v, { out_us: 8_000_000 }, MEDIA))
    expect(itemEnd(findItem(r, v)!.item)).toBe(6_500_000)
    expect(check(r, MEDIA)).toBeNull()
  })
  it('refuses times outside the file, out before in, overlaps and stills with an in point', () => {
    const d = scene()
    const v = items(d, 't_v1')[0]!.id
    expect(err(setItemTimes(d, v, { out_us: 11_000_000 }, MEDIA))).toMatch(/end of its file/)
    expect(err(setItemTimes(d, v, { in_us: 10_000_000 }, MEDIA))).toMatch(/in point/)
    expect(err(setItemTimes(d, v, { start_us: 5_000_000 }, MEDIA))).toMatch(/overlap/)
    expect(err(setItemTimes(d, v, { start_us: -1 }, MEDIA))).toMatch(/before 0/)
    const s = ok(appendClip(fresh(), m(D), MEDIA))
    expect(err(setItemTimes(s, items(s, 't_v1')[0]!.id, { in_us: 1_000_000 }, MEDIA))).toMatch(/still image/)
    expect(ok(setItemTimes(s, items(s, 't_v1')[0]!.id, { out_us: 2_000_000 }, MEDIA))).toBeTruthy()
  })
  it('snaps to the frame grid', () => {
    const d = scene()
    const v = items(d, 't_v1')[1]!.id
    expect(findItem(ok(setItemTimes(d, v, { start_us: 15_010_000 }, MEDIA)), v)!.item.start_us).toBe(15_000_000)
  })
})

describe('track management', () => {
  it('moves a track within its kind, refuses at the edge and when locked', () => {
    const d = ok(addTrack(fresh(), 'video'))
    const [top, low] = d.tracks.filter((t) => t.kind === 'video').map((t) => t.id) as [string, string]
    const r = ok(moveTrack(d, low, -1))
    expect(r.tracks.filter((t) => t.kind === 'video').map((t) => t.id)).toEqual([low, top])
    expect(err(moveTrack(d, top, -1))).toMatch(/already the top/)
    expect(err(moveTrack(setTrackProps(d, low, { locked: true }), low, -1))).toMatch(/is locked, so it cannot be moved/)
    expect(err(moveTrack(setTrackProps(d, top, { locked: true }), low, -1))).toMatch(/cannot swap/)
    // Audio tracks skip the caption track between kinds: only same-kind neighbours swap.
    const audio = fresh().tracks.filter((t) => t.kind === 'audio').map((t) => t.id)
    expect(ok(moveTrack(fresh(), audio[1]!, -1)).tracks.filter((t) => t.kind === 'audio').map((t) => t.id)).toEqual([audio[1], audio[0]])
  })
  it('renames with the server text rule, also on a locked track', () => {
    const d = setTrackProps(fresh(), 't_v1', { locked: true })
    expect(ok(renameTrack(d, 't_v1', '  B-roll ‮\u0007 ')).tracks[0]!.name).toBe('B-roll')
    expect(cleanName('a​b')).toBe('ab')
    expect(renameTrack(d, 't_v1', 'x'.repeat(60)).ok).toBe(true)
    expect(err(renameTrack(d, 't_v1', 'x'.repeat(61)))).toMatch(/1 to 60/)
    expect(renameTrack(d, 't_v1', '😀'.repeat(60)).ok).toBe(true)          // code points, as the server counts
    expect(err(renameTrack(d, 't_v1', ' \u0007 '))).toMatch(/1 to 60/)
  })
  it('sets an audio role and refuses one that conflicts with its ducking', () => {
    const d = fresh()
    const a = d.tracks.find((t) => t.kind === 'audio')!.id
    expect((ok(setTrackRole(d, a, 'effects')).tracks.find((t) => t.id === a) as AudioTrack).role).toBe('effects')
    const ducked = structuredClone(d)
    const mus = ducked.tracks.find((t) => t.kind === 'audio' && t.role === 'music') as AudioTrack
    mus.duck = { under: 'dialogue', amount_db: 12, attack_ms: 100, release_ms: 300 }
    expect(err(setTrackRole(ducked, mus.id, 'dialogue'))).toMatch(/own role/)
    expect(err(setTrackRole(d, 't_v1', 'music'))).toMatch(/audio track/)
  })
})

describe('box selection and Ctrl+A', () => {
  it('selects clips and cues touching the box on the chosen tracks, including ones out of view', () => {
    const d = scene()
    const [v0, v1] = items(d, 't_v1').map((i) => i.id)
    expect(boxSelect(d, 11_000_000, 13_000_000, ['t_v1'])).toEqual([v1])
    expect(boxSelect(d, 13_000_000, 9_000_000, ['t_v1', 't_a1']).sort()).toEqual([v0, v1, items(d, 't_a1')[0]!.id].sort())
    expect(boxSelect(d, 2_000_000, 2_500_000, [caps(d).id])).toEqual(['q_1'])
    expect(boxSelect(d, 100_000_000, 200_000_000, d.tracks.map((t) => t.id))).toEqual([])
    expect(allSelectable(d).length).toBe(5)
  })
})

describe('key map', () => {
  it('has no duplicate and no reserved combination', () => {
    expect(duplicateBindings()).toEqual([])
    expect(reservedBindings()).toEqual([])
    // the checks themselves work
    expect(duplicateBindings([...KEYMAP, KEYMAP[0]!]).length).toBeGreaterThan(0)
    expect(reservedBindings([{ ...KEYMAP[0]!, key: 'w', ctrl: true }]).length).toBe(1)
    expect(RESERVED.some((r) => r.key === '0' && r.ctrl)).toBe(true)
  })
  it('matches keys the way the plan lists them', () => {
    expect(matchKey(key(','))).toBe('nudgeFrameBack')
    expect(matchKey(key('<', { shift: true }))).toBe('nudgeSecondBack')       // US layout: Shift+,
    expect(matchKey(key('<'))).toBe('nudgeSecondBack')                        // layouts with a < key
    expect(matchKey(key('>', { shift: true }))).toBe('nudgeSecondForward')
    expect(matchKey(key('ArrowLeft'))).toBe('frameBack')
    expect(matchKey(key('ArrowLeft', { shift: true }))).toBe('secondBack')
    expect(matchKey(key('ArrowLeft', { ctrl: true }))).toBe('focusPrevClip')
    expect(matchKey(key('ArrowLeft', { alt: true }))).toBeNull()             // browser Back stays the browser's
    expect(matchKey(key('=', { ctrl: true }))).toBeNull()                    // page zoom stays the browser's
    expect(matchKey(key('+', { shift: true }))).toBe('zoomIn')
    expect(matchKey(key('Add'))).toBe('zoomIn')
    expect(matchKey(key('-'))).toBe('zoomOut')
    expect(matchKey(key('?', { shift: true }))).toBe('help')
    expect(matchKey(key('S', { shift: true }))).toBeNull()                    // Shift+S is not split
    expect(matchKey(key('s'))).toBe('split')
    expect(matchKey(key('s', { ctrl: true }))).toBe('save')
    expect(matchKey(key('z', { meta: true, shift: true }))).toBe('redo')
    expect(matchKey(key('a', { ctrl: true }))).toBe('selectAll')
    expect(matchKey(key('Enter'))).toBe('toggleSelect')
  })
  it('J / K / L shuttle: 1×, 2×, 4×, reversing starts again at 1×, K stops', () => {
    let r = 0
    const seq = ['l', 'l', 'l', 'l', 'j', 'j', 'j', 'j', 'k', 'j', 'l'] as const
    const out = seq.map((k) => (r = nextShuttle(r, k)))
    expect(out).toEqual([1, 2, 4, 4, -1, -2, -4, -4, 0, -1, 1])
  })
})

describe('roving focus and accessible names', () => {
  it('moves along a track, to the nearest clip on the next track, and skips empty tracks', () => {
    let d = scene()
    d = ok(addTrack(d, 'audio'))                                      // an empty audio track
    d = ok(splitAt(d, 5_000_000, [items(d, 't_v1')[0]!.id], MEDIA))
    const v = items(d, 't_v1').map((i) => i.id), a = items(d, 't_a1').map((i) => i.id)
    expect(moveFocus(d, null, 'next')).toBe(v[0])
    expect(moveFocus(d, v[0]!, 'next')).toBe(v[1])
    expect(moveFocus(d, v[2]!, 'next')).toBe(v[2])                     // stops at the end
    expect(moveFocus(d, v[0]!, 'prev')).toBe(v[0])
    expect(moveFocus(d, v[1]!, 'down')).toBe(a[1])                    // the audio half under it
    expect(moveFocus(d, v[2]!, 'down')).toBe(a[1])                    // nearest in time
    expect(moveFocus(d, a[0]!, 'down')).toBe('q_1')                   // the empty audio tracks are skipped
    expect(moveFocus(d, 'q_2', 'up')).toBe(a[1])
    expect(moveFocus(d, v[0]!, 'up')).toBe(v[0])                      // top track: stays
  })
  it('gives each track one tab stop: the remembered clip, else the first', () => {
    const d = scene()
    const v = items(d, 't_v1').map((i) => i.id)
    expect([...rovingStops(d, {})].sort()).toEqual([v[0], items(d, 't_a1')[0]!.id, 'q_1'].sort())
    expect(rovingStops(d, { t_v1: v[1]! }).has(v[1]!)).toBe(true)
    expect(rovingStops(d, { t_v1: 'gone' }).has(v[0]!)).toBe(true)
  })
  it('names clips and captions in full', () => {
    const d = scene()
    const t = d.tracks[0]!, fps = d.settings.fps
    expect(clipName({ filename: 'interview.mp4', track: t, start: 12_100_000, end: 19_333_334, fps, linked: true, selected: true }))
      .toBe('Clip interview.mp4 on Video 1, 0:00:12:03 to 0:00:19:10, linked, selected')
    expect(cueName({ text: 'Hello\nthere', track: caps(d), start: 0, end: 1_000_000, fps }))
      .toBe('Caption “Hello there” on Captions, 0:00:00:00 to 0:00:01:00')
    const long = 'A caption sentence that runs well past sixty characters, as speech-to-text often makes'
    expect(cueName({ text: long, track: caps(d), start: 0, end: 1_000_000, fps })).toContain(`“${long}”`)
    expect(selectionText(d, [items(d, 't_v1')[0]!.id, 'q_1', 'q_2'])).toBe('1 clip and 2 captions selected')
    expect(selectionText(d, [])).toBe('Nothing selected')
  })
})

describe('time fields', () => {
  const f30 = { num: 30, den: 1 }, ntsc = { num: 30000, den: 1001 }
  it('reads the displayed timecode back exactly', () => {
    for (const fps of [f30, ntsc]) for (const f of [0, 1, 29, 30, 1799, 107_891]) {
      const t = timeOf(f, fps)
      expect(parseTime(timecode(t, fps), fps)).toBe(t)
    }
  })
  it('reads seconds and minutes:seconds, and refuses nonsense', () => {
    expect(parseTime('12.5', f30)).toBe(12_500_000)
    expect(parseTime('1:02.25', f30)).toBe(62_250_000)
    expect(parseTime('1:00:00', f30)).toBe(3_600_000_000)
    for (const bad of ['', 'abc', '0:00:00:30', '1:60', '-1', '1:2:3:4:5', '0:0.5:00', '1e3']) expect(parseTime(bad, f30)).toBeNull()
  })
})

describe('focus-ring CSS rules', () => {
  const css = (f: string) => readFileSync(fileURLToPath(new URL(`../../styles/${f}`, import.meta.url)), 'utf-8')
  const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
  const lum = (h: string) => hex(h).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((s, c, i) => s + c * [0.2126, 0.7152, 0.0722][i]!, 0)
  const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p) as [number, number]; return (x + 0.05) / (y + 0.05) }
  it('the ring colour has at least 3:1 contrast on every surface', () => {
    const tokens = css('tokens.css')
    const v = (name: string) => tokens.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`))![1]!
    for (const surface of ['bg', 'sidebar', 'panel', 'card', 'card-hover']) expect(ratio(v('focus-ring'), v(surface))).toBeGreaterThanOrEqual(3)
  })
  it('muted text (ink-3) has at least 4.5:1 contrast on every surface (axe color-contrast)', () => {
    const tokens = css('tokens.css')
    const v = (name: string) => tokens.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`))![1]!
    for (const surface of ['bg', 'sidebar', 'panel', 'card', 'card-hover']) expect(ratio(v('ink-3'), v(surface))).toBeGreaterThanOrEqual(4.5)
  })
  it('clips, cues and clipped containers draw a ring that is not cut off', () => {
    const vs = css('video-studio.css')
    expect(vs).toMatch(/\.tl-clip:focus-visible, \.tl-cue:focus-visible \{ z-index: 4; box-shadow: 0 0 0 2px var\(--bg\), 0 0 0 4px var\(--focus-ring\)/)
    expect(vs).toMatch(/\.view-tab:focus-visible \{ box-shadow: inset/)
    expect(vs).toMatch(/\.tl-add:focus-visible, \.tl-resize:focus-visible \{ box-shadow: inset/)
    expect(css('global.css')).toMatch(/\.tab:focus-visible \{ box-shadow: inset/)
    expect(css('global.css')).toMatch(/scroll-margin: 8px/)
    expect(css('global.css')).toMatch(/:focus-visible \{ outline: none; box-shadow: var\(--focus\)/)
    expect(css('global.css')).toMatch(/prefers-reduced-motion: reduce/)
  })
})

describe('quick preview wiring', () => {
  // The preview's playback effect depends on onTime/onPlaying: an inline arrow
  // there restarts the effect on every render, which paused every clip as soon
  // as anything was edited during playback (found by phase3_m3_closeout).
  it('passes stable callbacks to QuickPreview', () => {
    const page = readFileSync(fileURLToPath(new URL('../../pages/VideoStudio/VideoStudioPage.tsx', import.meta.url)), 'utf-8')
    const tag = page.slice(page.indexOf('<QuickPreview'), page.indexOf('/>', page.indexOf('<QuickPreview')))
    expect(tag).not.toMatch(/on(Time|Playing)=\{\s*\(/)
  })
})

describe('keyboard shortcut guide (S1 follow-up)', () => {
  const src = (rel: string) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf-8')
  const page = src('../../pages/VideoStudio/VideoStudioPage.tsx')
  const HELP_FIXTURE = fileURLToPath(new URL('../../../../tests/fixtures/e2e/m6_keyboard_help.json', import.meta.url))

  it('shows every binding of the key map exactly once, in the six groups, in order', () => {
    const groups = helpRows()
    expect(groups.map((g) => g.group)).toEqual(KEY_GROUPS)
    expect(KEY_GROUPS).toEqual(['Playback', 'Playhead navigation', 'Clip and caption editing',
      'Selection and keyboard focus', 'Timeline zoom and view', 'General actions'])
    for (const g of groups) expect(g.rows.length).toBeGreaterThan(0)
    const shown = groups.flatMap((g) => g.rows.filter((r) => !r.mouse).flatMap((r) => r.keys.map((k) => `${g.group}|${k}`)))
    expect(shown.sort()).toEqual(KEYMAP.map((b) => `${b.group}|${b.label}`).sort())
    expect(new Set(shown).size).toBe(shown.length)
    expect(groups.flatMap((g) => g.rows.filter((r) => r.mouse)).length).toBe(GESTURES.length)
  })

  it('gives the bindings of one action one description and one group (the row they share)', () => {
    for (const b of KEYMAP) {
      const same = KEYMAP.filter((x) => x.action === b.action)
      expect(new Set(same.map((x) => x.help)).size, b.action).toBe(1)
      expect(new Set(same.map((x) => x.group)).size, b.action).toBe(1)
      expect(b.help.length, b.action).toBeGreaterThan(8)
    }
  })

  it('lists only shortcuts the key handler implements, and the handler acts only on listed ones', () => {
    const handled = new Set([...page.matchAll(/case '(\w+)'/g)].map((x) => x[1]))
    if (/action === 'save'\) \{ e\.preventDefault\(\); if \(!previewing\) void saveNow\(\)/.test(page)) handled.add('save')
    const listed = new Set(KEYMAP.map((b) => b.action))
    expect([...listed].filter((a) => !handled.has(a))).toEqual([])
    expect([...handled].filter((a) => !listed.has(a as never))).toEqual([])
  })

  it('explains the similar shortcuts and when shortcuts work', () => {
    const notes = KEY_NOTES.join(' ')
    for (const s of ['arrow keys move the playhead', 'Comma and period', 'Ctrl+arrow keys only move keyboard focus',
      'Shift+drag selects', 'Ctrl+Shift+drag adds']) expect(notes).toContain(s)
    const when = KEY_CONDITIONS.join(' ')
    for (const s of ['editor has focus', 'type in a text, number or time field', 'dialog']) expect(when).toContain(s)
  })

  it('builds tooltips from the key map', () => {
    expect(shortcutHint('playPause')).toBe('Space')
    expect(shortcutHint('split')).toBe('S')
    expect(shortcutHint('zoomIn')).toBe('= or +')
    expect(shortcutHint('zoomOut')).toBe('−')
    expect(shortcutHint('help')).toBe('?')
    expect(shortcutHint('redo')).toBe('Ctrl+Shift+Z or Ctrl+Y')
    // No hand-written key names left in the timeline and preview tooltips.
    for (const f of ['./TimelinePanel.tsx', './QuickPreview.tsx'])
      expect(src(f), f).not.toMatch(/title="[^"]*\((Ctrl\+|Shift\+|Space|Home|S|Delete)[^"]*\)"/)
    expect(src('./TimelinePanel.tsx')).toContain("Keyboard shortcuts ({hint('help')})")
  })

  it('lets Space select a focused clip or caption and leaves Space and Enter to every other control', () => {
    expect(page).toContain("const act = onItem && action === 'playPause' ? 'toggleSelect' : action")
    expect(page).toContain('const onButton = !onItem && pressesOwnKeys(target)')
    expect(page).toContain('switch (act) {')
    const keymapSrc = src('./keymap.ts')
    const roles = keymapSrc.slice(keymapSrc.indexOf('PRESS_ROLES = new Set(['), keymapSrc.indexOf('])', keymapSrc.indexOf('PRESS_ROLES')))
    for (const r of ['button', 'checkbox', 'switch', 'radio', 'tab']) expect(roles).toContain(`'${r}'`)
  })

  it('checks the dialog and typing guards before Ctrl+S', () => {
    const guard = page.indexOf('if (dialogOpen() || ownsKeys(target) || !doc)')
    const save = page.indexOf("if (action === 'save') { e.preventDefault(); if (!previewing) void saveNow()")
    expect(guard).toBeGreaterThan(0)
    expect(save).toBeGreaterThan(guard)
    expect(page.indexOf('void saveNow()')).toBe(save + "if (action === 'save') { e.preventDefault(); if (!previewing) ".length)
  })

  it('matches the guide fixture the browser test compares the dialog with', () => {
    const body = { conditions: KEY_CONDITIONS, notes: KEY_NOTES, groups: helpRows() }
    if (process.env.UPDATE_FIXTURES === '1') writeFileSync(HELP_FIXTURE, `${JSON.stringify(body, null, 2)}\n`)
    expect(JSON.parse(readFileSync(HELP_FIXTURE, 'utf-8'))).toEqual(body)
  })
})
