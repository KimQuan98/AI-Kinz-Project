// M6 S4: the transcription panel's pure helpers (PHASE3_M6_PLAN §3.2, §5.1).
import { describe, expect, it } from 'vitest'
import type { Media } from '../../types/api'
import type { AudioItem, AudioTrack, Timeline } from '../../types/video'
import { replaceCues } from './captionCommands'
import { clock, languageName, timelineUsOf, transcribeSources } from './transcribeHelpers'

const item = (id: string, media_id: string, start_us: number, in_us: number, out_us: number, speed = 1): AudioItem => ({
  id, media_id, link: null, start_us, in_us, out_us, speed, effects: [], transition_in: null, gain_db: 0, muted: false,
  fade_in_us: 0, fade_out_us: 0,
})
const atrack = (id: string, items: AudioItem[]): AudioTrack => ({
  id, kind: 'audio', name: id, role: 'dialogue', gain_db: 0, muted: false, solo: false, locked: false, duck: null, items,
})
const media = (id: string, media_type: Media['media_type'], has_audio: boolean): Media =>
  ({ id, media_type, has_audio, filename: `${id}.mp4` }) as Media
const doc = (tracks: Timeline['tracks']): Timeline =>
  ({ settings: { fps: { num: 30, den: 1 } }, tracks, markers: [] }) as unknown as Timeline

describe('transcribeSources', () => {
  it('lists each file with sound once per audio track, in timeline order', () => {
    const d = doc([
      atrack('A1', [item('i1', 'm1', 0, 0, 5e6), item('i2', 'm1', 6e6, 0, 5e6), item('i3', 'm2', 12e6, 0, 5e6)]),
      atrack('A2', [item('i4', 'm1', 0, 0, 5e6), item('i5', 'mute', 0, 0, 5e6), item('i6', 'img', 0, 0, 5e6)]),
    ])
    const ms = [media('m1', 'video', true), media('m2', 'audio', true), media('mute', 'video', false), media('img', 'image', false)]
    expect(transcribeSources(d, ms).map((s) => s.key)).toEqual(['A1|m1', 'A1|m2', 'A2|m1'])
  })
  it('ignores files not in the project list (removed) and caption/video tracks', () => {
    const d = doc([atrack('A1', [item('i1', 'gone', 0, 0, 5e6)])])
    expect(transcribeSources(d, [])).toEqual([])
  })
})

describe('timelineUsOf (select a word → show that moment)', () => {
  const t = atrack('A1', [item('b', 'm1', 20e6, 30e6, 40e6, 2), item('a', 'm1', 5e6, 0, 10e6)])
  it('maps a source time through the first clip that shows it', () => {
    expect(timelineUsOf(t, 'm1', 2.5)).toBe(7_500_000)
    expect(timelineUsOf(t, 'm1', 34)).toBe(22_000_000)          // speed 2: 4 s of source = 2 s
  })
  it('is null outside every clip and for another file', () => {
    expect(timelineUsOf(t, 'm1', 15)).toBeNull()
    expect(timelineUsOf(t, 'm1', 10)).toBeNull()                 // out point is exclusive
    expect(timelineUsOf(t, 'm2', 2)).toBeNull()
  })
})

describe('labels', () => {
  it('clock', () => {
    expect(clock(0)).toBe('0:00')
    expect(clock(61.9)).toBe('1:01')
    expect(clock(3725)).toBe('1:02:05')
  })
  it('language names keep the code', () => {
    expect(languageName('en')).toBe('English (en)')
    expect(languageName('jw')).toMatch(/\(jw\)$/)
    expect(languageName('haw')).toMatch(/\(haw\)$/)
  })
})

describe('applying generated captions is one edit', () => {
  it('replaces the track cues in one EditResult', () => {
    const d = doc([{ id: 'C1', kind: 'caption', name: 'Captions', language: 'en', hidden: false, locked: false, style: {},
      cues: [{ id: 'old', start_us: 0, end_us: 1e6, text: 'old' }] } as never])
    const r = replaceCues(d, 'C1', [{ start_us: 0, end_us: 1_000_000, text: 'Hello' }, { start_us: 1_000_000, end_us: 2_500_000, text: 'world' }])
    expect(r.ok).toBe(true)
    if (!r.ok) return
    const t = r.doc.tracks[0] as { cues: { text: string }[] }
    expect(t.cues.map((c) => c.text)).toEqual(['Hello', 'world'])
  })
})
