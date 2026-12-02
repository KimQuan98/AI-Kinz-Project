// Quick-preview playback rules (pure; unit-tested). The browser plays the
// timeline from the preview copies: what is seen and heard at a time t.
import type { AudioItem, AudioTrack, Timeline, VideoItem, VideoTrack } from '../../types/video'
import { itemEnd } from './commands'

/** The clip each time point shows: the top visible video track wins. */
export function pictureAt(doc: Timeline, t: number): { item: VideoItem; track: VideoTrack } | null {
  for (const tr of doc.tracks) {
    if (tr.kind !== 'video' || tr.hidden) continue
    const item = tr.items.find((i) => i.start_us <= t && t < itemEnd(i))
    if (item) return { item, track: tr }
  }
  return null
}

/** Audio clips heard at time t, honouring track mute, solo and clip mute. */
export function audioAt(doc: Timeline, t: number): { item: AudioItem; track: AudioTrack }[] {
  const tracks = doc.tracks.filter((x): x is AudioTrack => x.kind === 'audio')
  const solo = tracks.some((x) => x.solo)
  const out: { item: AudioItem; track: AudioTrack }[] = []
  for (const tr of tracks) {
    if (tr.muted || (solo && !tr.solo)) continue
    for (const item of tr.items) if (!item.muted && item.start_us <= t && t < itemEnd(item)) out.push({ item, track: tr })
  }
  return out
}

/** Linear gain of a clip at time t: clip + track gain, times the fades. */
export function gainAt(item: AudioItem, track: AudioTrack, t: number): number {
  const db = item.gain_db + track.gain_db
  let g = Math.pow(10, db / 20)
  const into = t - item.start_us, left = itemEnd(item) - t
  if (item.fade_in_us > 0 && into < item.fade_in_us) g *= Math.max(0, into / item.fade_in_us)
  if (item.fade_out_us > 0 && left < item.fade_out_us) g *= Math.max(0, left / item.fade_out_us)
  return g
}

/** Position in the source file (s) shown at timeline time t (µs). */
export const sourceTime = (it: { start_us: number; in_us: number; speed: number }, t: number) => (it.in_us + (t - it.start_us) * it.speed) / 1e6
