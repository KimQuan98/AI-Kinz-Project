import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { AudioItem, AudioTrack, Timeline } from '../../types/video'
import { type MediaInfo, addClip, addTrack, moveClips, setClipProps, setTrackProps } from './commands'
import { audioAt, gainAt, pictureAt, sourceTime } from './playback'

const CMD = fileURLToPath(new URL('../../../../tests/fixtures/timeline/commands/', import.meta.url))
const base = JSON.parse(readFileSync(join(CMD, 'base.json'), 'utf-8')) as { media: Record<string, Omit<MediaInfo, 'id'>>; timeline: Timeline }
const MEDIA = new Map<string, MediaInfo>(Object.entries(base.media).map(([id, m]) => [id, { id, ...m }]))
const A = 'a'.repeat(32), B = 'b'.repeat(32), C = 'c'.repeat(32)
const ok = (r: ReturnType<typeof addClip>) => { if (!r.ok) throw new Error(r.error); return r.doc }

describe('what the quick preview shows and plays', () => {
  it('the top visible video track wins; hidden tracks are skipped', () => {
    let d = ok(addClip(structuredClone(base.timeline), MEDIA.get(A)!, 0, MEDIA))
    d = ok(addTrack(d, 'video'))
    const top = d.tracks[0]!.id
    d = ok(addClip(d, MEDIA.get(B)!, 2_000_000, MEDIA, { videoTrack: top }))
    expect(pictureAt(d, 1_000_000)?.item.media_id).toBe(A)
    expect(pictureAt(d, 3_000_000)?.item.media_id).toBe(B)
    expect(pictureAt(setTrackProps(d, top, { hidden: true }), 3_000_000)?.item.media_id).toBe(A)
    expect(pictureAt(d, 60_000_000)).toBeNull()                              // gap: background colour
  })
  it('audio honours track mute, solo and clip mute', () => {
    let d = ok(addClip(structuredClone(base.timeline), MEDIA.get(A)!, 0, MEDIA))       // dialogue
    d = ok(addClip(d, MEDIA.get(C)!, 0, MEDIA, { audioTrack: 't_a2' }))              // music
    expect(audioAt(d, 1_000_000).map((x) => x.track.id).sort()).toEqual(['t_a1', 't_a2'])
    expect(audioAt(setTrackProps(d, 't_a2', { muted: true }), 1_000_000).map((x) => x.track.id)).toEqual(['t_a1'])
    expect(audioAt(setTrackProps(d, 't_a2', { solo: true }), 1_000_000).map((x) => x.track.id)).toEqual(['t_a2'])
    const music = (d.tracks.find((t) => t.id === 't_a2') as AudioTrack).items[0]!
    const muted = setClipProps(d, music.id, { muted: true }, MEDIA)
    expect(muted.ok && audioAt(muted.doc, 1_000_000).map((x) => x.track.id)).toEqual(['t_a1'])
  })
  it('gain combines clip and track dB with linear fades', () => {
    const item = { start_us: 0, in_us: 0, out_us: 10_000_000, speed: 1, gain_db: -6, fade_in_us: 2_000_000, fade_out_us: 1_000_000 } as AudioItem
    const track = { gain_db: 6 } as AudioTrack
    expect(gainAt(item, track, 5_000_000)).toBeCloseTo(1)
    expect(gainAt(item, track, 1_000_000)).toBeCloseTo(0.5)
    expect(gainAt(item, track, 9_500_000)).toBeCloseTo(0.5)
    expect(gainAt({ ...item, gain_db: 0, fade_in_us: 0, fade_out_us: 0 }, { gain_db: 6 } as AudioTrack, 1)).toBeCloseTo(1.995, 2)
  })
  it('maps timeline time to source time with in point and speed, and follows a move', () => {
    expect(sourceTime({ start_us: 2_000_000, in_us: 1_000_000, speed: 2 }, 3_000_000)).toBe(3)
    const d = ok(addClip(structuredClone(base.timeline), MEDIA.get(B)!, 0, MEDIA))
    const id = d.tracks[0]!.kind === 'video' ? d.tracks[0]!.items[0]!.id : ''
    const moved = moveClips(d, [id], 4_000_000, MEDIA)
    expect(moved.ok && pictureAt(moved.doc, 1_000_000)).toBeNull()
    expect(moved.ok && pictureAt(moved.doc, 5_000_000)?.item.id).toBe(id)
  })
})
