// Keyboard focus and accessible names on the timeline (PHASE3_M6_PLAN §8.4).
// Pure: the panel renders roving tab stops from these and moves DOM focus.
import type { Fps, Timeline, Track } from '../../types/video'
import { type Item, itemEnd } from './commands'
import { timecode } from './time'

export interface Stop { id: string; trackId: string; start: number; end: number }

/** Clips and cues of each track in time order (only tracks that have some). */
export function stopsByTrack(doc: Timeline): { trackId: string; stops: Stop[] }[] {
  return doc.tracks.map((t) => ({
    trackId: t.id,
    stops: (t.kind === 'caption'
      ? t.cues.map((c) => ({ id: c.id, trackId: t.id, start: c.start_us, end: c.end_us }))
      : (t.items as Item[]).map((i) => ({ id: i.id, trackId: t.id, start: i.start_us, end: itemEnd(i) })))
      .sort((a, b) => a.start - b.start || (a.id < b.id ? -1 : 1)),
  })).filter((x) => x.stops.length > 0)
}

/**
 * Where focus goes from `current`:
 *   prev / next   the neighbouring clip on the same track (stops at the ends);
 *   up / down     the clip on the nearest track above or below that has clips,
 *                 the one closest in time to the current clip (skipping empty tracks).
 * With nothing focused, the first clip of the first track.
 */
export function moveFocus(doc: Timeline, current: string | null, dir: 'prev' | 'next' | 'up' | 'down'): string | null {
  const rows = stopsByTrack(doc)
  if (!rows.length) return null
  const ri = current ? rows.findIndex((r) => r.stops.some((s) => s.id === current)) : -1
  if (ri < 0) return rows[0]!.stops[0]!.id
  const row = rows[ri]!
  const si = row.stops.findIndex((s) => s.id === current)
  const cur = row.stops[si]!
  if (dir === 'prev') return row.stops[Math.max(0, si - 1)]!.id
  if (dir === 'next') return row.stops[Math.min(row.stops.length - 1, si + 1)]!.id
  const target = rows[ri + (dir === 'up' ? -1 : 1)]
  if (!target) return cur.id
  const mid = (cur.start + cur.end) / 2
  // A clip containing the middle of the current one wins; otherwise the nearest edge (+1 so containment always wins).
  const dist = (s: Stop) => (s.start <= mid && mid < s.end ? 0 : 1 + Math.min(Math.abs(s.start - mid), Math.abs(s.end - mid)))
  let best = target.stops[0]!
  for (const s of target.stops) if (dist(s) < dist(best)) best = s
  return best.id
}

/**
 * The one tab stop of each track (roving tabindex): the clip last focused on
 * that track if it still exists, else its first clip.
 */
export function rovingStops(doc: Timeline, remembered: Record<string, string>): Set<string> {
  const out = new Set<string>()
  for (const { trackId, stops } of stopsByTrack(doc)) {
    const r = remembered[trackId]
    out.add(r && stops.some((s) => s.id === r) ? r : stops[0]!.id)
  }
  return out
}

/** "Clip interview.mp4 on Video 1, 0:00:12:03 to 0:00:19:10, linked, selected". */
export function clipName(opts: { filename: string | null | undefined; track: Track; start: number; end: number; fps: Fps
  linked?: boolean; selected?: boolean; muted?: boolean; locked?: boolean; speed?: number }): string {
  const parts = [`Clip ${opts.filename ?? 'missing media'} on ${opts.track.name}`,
    `${timecode(opts.start, opts.fps)} to ${timecode(opts.end, opts.fps)}`]
  if (opts.speed && opts.speed !== 1) parts.push(`${opts.speed}× speed`)
  if (opts.linked) parts.push('linked')
  if (opts.muted) parts.push('muted')
  if (opts.locked) parts.push('track locked')
  if (opts.selected) parts.push('selected')
  return parts.join(', ')
}

/** The full caption text is kept in the name: the cue shows all of it, and WCAG 2.5.3 (axe
 *  label-content-name-mismatch, found in S5) needs the visible text inside the accessible name. */
export function cueName(opts: { text: string; track: Track; start: number; end: number; fps: Fps; selected?: boolean }): string {
  const text = opts.text.replace(/\s+/g, ' ').trim()
  return [`Caption “${text}” on ${opts.track.name}`, `${timecode(opts.start, opts.fps)} to ${timecode(opts.end, opts.fps)}`,
    ...(opts.selected ? ['selected'] : [])].join(', ')
}

/** A caption group at low zoom (S2 UX review 2): "Group of 3 captions on Captions, 0:01:40:00 to 0:01:40:18,
 *  1 selected. Too close together to show one by one at this zoom; press Enter to zoom in". */
export function cueGroupName(opts: { count: number; track: Track; start: number; end: number; fps: Fps; selected?: number }): string {
  return [`Group of ${opts.count} captions on ${opts.track.name}`, `${timecode(opts.start, opts.fps)} to ${timecode(opts.end, opts.fps)}`,
    ...(opts.selected ? [`${opts.selected} selected`] : [])].join(', ')
    + '. Too close together to show one by one at this zoom; press Enter to zoom in'
}

/** "3 clips and 1 caption selected", "Nothing selected". */
export function selectionText(doc: Timeline, ids: string[]): string {
  const cues = new Set(doc.tracks.flatMap((t) => (t.kind === 'caption' ? t.cues.map((c) => c.id) : [])))
  const nCue = ids.filter((id) => cues.has(id)).length
  const nClip = ids.length - nCue
  if (!ids.length) return 'Nothing selected'
  const p = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`
  return `${[nClip ? p(nClip, 'clip') : '', nCue ? p(nCue, 'caption') : ''].filter(Boolean).join(' and ')} selected`
}
