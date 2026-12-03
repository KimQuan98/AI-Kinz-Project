// Timeline editing commands (PHASE3_PLAN M3). Pure functions: a document in,
// a new document (or a reason it cannot be done) out. They never mutate the
// input, so undo/redo is just keeping earlier documents.
//
// Rules mirror studio_api/video/timeline.py, which stays the authority (every
// save is re-validated there):
//   * times are integer µs; edits land on the sequence frame grid
//   * clip length = round_half_even((out − in) / speed), like Python's round()
//   * no overlaps on a track, checked on the frame grid (video) or the sample
//     grid (audio), exactly as the server does
//   * linked clips (same `link`) share one media item, one clip per track kind,
//     and move / trim / split / delete together
//   * locked tracks are never changed: a command that would touch any clip
//     on a locked track (including a linked partner) is refused as a whole
import type { AudioItem, AudioTrack, Fps, Timeline, Track, VideoItem, VideoTrack } from '../../types/video'
import { frameOf, timeOf } from './time'

export type Item = VideoItem | AudioItem
export type EditTrack = VideoTrack | AudioTrack

export interface MediaInfo {
  id: string
  media_type: 'video' | 'audio' | 'image'
  duration_us: number | null           // null for still images
  has_video: boolean
  has_audio: boolean
  filename?: string | null
}

export type EditResult = { ok: true; doc: Timeline; select?: string[]; note?: string }
  | { ok: false; error: string; code?: 'no_audio_track' }

export const STILL_DEFAULT_US = 5_000_000
export const MAX_DURATION_US = 4 * 3600 * 1_000_000
export const LIMITS = { video_tracks: 8, audio_tracks: 8, items: 2000 }

// ── arithmetic shared with the server ──────────────────────────────────────

/** Python's round(): halves go to the even neighbour. */
export function roundHalfEven(x: number): number {
  const f = Math.floor(x)
  const d = x - f
  if (d > 0.5) return f + 1
  if (d < 0.5) return f
  return f % 2 === 0 ? f : f + 1
}

export const itemLen = (it: Pick<Item, 'in_us' | 'out_us' | 'speed'>) => roundHalfEven((it.out_us - it.in_us) / it.speed)
export const itemEnd = (it: Pick<Item, 'start_us' | 'in_us' | 'out_us' | 'speed'>) => it.start_us + itemLen(it)

/** Snap a time to the start of the frame that contains it. */
export const toFrame = (t: number, fps: Fps) => timeOf(frameOf(Math.max(0, Math.round(t)), fps), fps)
export const frameUs = (fps: Fps) => timeOf(1, fps)

function grid(track: EditTrack, doc: Timeline): Fps {
  return track.kind === 'audio' ? { num: doc.settings.sample_rate, den: 1 } : doc.settings.fps
}

/** (L, R): frames of a transition before and after the cut (§4.2.1). */
export function splitTransition(d: number): [number, number] {
  const L = Math.floor(d / 2)
  return [L, d - L]
}

/** [S, E) on the track's grid (server: timebase.item_frames). */
export function itemFrames(it: Item, g: Fps): [number, number] {
  return [frameOf(it.start_us, g), frameOf(it.start_us + itemLen(it), g)]
}

// ── ids and lookups ────────────────────────────────────────────────────────

export function allIds(doc: Timeline): Set<string> {
  const s = new Set<string>()
  for (const t of doc.tracks) {
    s.add(t.id)
    if (t.kind === 'caption') t.cues.forEach((c) => s.add(c.id))
    else t.items.forEach((i) => { s.add(i.id); if (i.link) s.add(i.link) })
  }
  doc.markers.forEach((m) => s.add(m.id))
  return s
}

/** A fresh id like the server expects: letter, underscore, a-z0-9. */
export function newId(prefix: string, taken: Set<string>): string {
  for (;;) {
    const id = `${prefix}_${Math.random().toString(36).slice(2, 10).padEnd(8, '0')}`
    if (!taken.has(id)) { taken.add(id); return id }
  }
}

export function editTracks(doc: Timeline): EditTrack[] {
  return doc.tracks.filter((t): t is EditTrack => t.kind !== 'caption')
}

export function findItem(doc: Timeline, id: string): { track: EditTrack; item: Item } | null {
  for (const t of editTracks(doc)) {
    const item = (t.items as Item[]).find((i) => i.id === id)
    if (item) return { track: t, item }
  }
  return null
}

/** The item ids plus every clip linked to them. */
export function withLinked(doc: Timeline, ids: Iterable<string>): Set<string> {
  const out = new Set(ids)
  const links = new Set<string>()
  for (const id of out) { const f = findItem(doc, id); if (f?.item.link) links.add(f.item.link) }
  if (links.size) for (const t of editTracks(doc)) for (const i of t.items as Item[]) if (i.link && links.has(i.link)) out.add(i.id)
  return out
}

function clone(doc: Timeline): Timeline { return structuredClone(doc) }

function sortItems(t: EditTrack) { (t.items as Item[]).sort((a, b) => a.start_us - b.start_us || (a.id < b.id ? -1 : 1)) }

// ── validation (same rules as the server, used before an edit is accepted) ─

/** Why the document would be refused, or null. Clip/transition subset of the
 *  server's checks: overlaps, bounds, link groups, transitions, limits. */
export function check(doc: Timeline, media: Map<string, MediaInfo>): string | null {
  let n = 0
  const linkGroups = new Map<string, { kinds: string[]; media: Set<string> }>()
  const counts = { video: 0, audio: 0 }
  for (const t of editTracks(doc)) {
    counts[t.kind] += 1
    const g = grid(t, doc)
    const items = [...(t.items as Item[])].sort((a, b) => a.start_us - b.start_us || (a.id < b.id ? -1 : 1))
    let prevEnd = -1
    let prevItem: Item | null = null
    for (const it of items) {
      n += 1
      const m = media.get(it.media_id)
      if (it.start_us < 0 || it.in_us < 0 || it.out_us <= it.in_us) return `“${m?.filename ?? 'A clip'}” has an invalid range.`
      if (m) {
        if (m.media_type === 'image') {
          if (it.in_us !== 0 || it.speed !== 1) return 'A still image starts at 0 and plays at normal speed.'
        } else if (m.duration_us != null && it.out_us > m.duration_us + frameUs(doc.settings.fps)) {
          return `“${m.filename ?? 'A clip'}” would end after the end of its file.`
        }
        if (t.kind === 'audio' && !m.has_audio) return 'An audio track needs a file with sound.'
        if (t.kind === 'video' && !(m.has_video || m.media_type === 'image')) return 'A video track needs a video or an image.'
      }
      const [s, e] = itemFrames(it, g)
      if (e - s < 1) return 'A clip must be at least one frame long.'
      if (s < prevEnd) return `Clips would overlap on “${t.name}”.`
      if (itemEnd(it) > MAX_DURATION_US) return 'The sequence would be longer than 4 hours.'
      if (it.transition_in) {
        if (!prevItem || prevEnd !== s) return 'A transition needs a clip that ends exactly where the next one starts.'
        const [L, R] = splitTransition(Math.max(1, frameOf(it.transition_in.duration_us, g)))
        const [ps, pe] = itemFrames(prevItem, g)
        if (L > pe - ps || R > e - s) return 'A transition is longer than the clips around it.'
      }
      const nextTr = items[items.indexOf(it) + 1]?.transition_in
      if (it.transition_in && nextTr) {
        const R = splitTransition(Math.max(1, frameOf(it.transition_in.duration_us, g)))[1]
        const L2 = splitTransition(Math.max(1, frameOf(nextTr.duration_us, g)))[0]
        if (R + L2 > e - s) return 'A clip is too short for the transitions on both of its ends.'
      }
      if (it.link) {
        const gk = linkGroups.get(it.link) ?? { kinds: [], media: new Set<string>() }
        gk.kinds.push(t.kind); gk.media.add(it.media_id)
        linkGroups.set(it.link, gk)
      }
      prevEnd = e
      prevItem = it
    }
  }
  for (const t of doc.tracks) {
    if (t.kind !== 'caption') continue
    const cues = [...t.cues].sort((a, b) => a.start_us - b.start_us || a.end_us - b.end_us)
    for (let i = 1; i < cues.length; i++) if (cues[i]!.start_us < cues[i - 1]!.end_us) return 'Captions would overlap.'
  }
  if (counts.video > LIMITS.video_tracks || counts.audio > LIMITS.audio_tracks) return 'Too many tracks.'
  if (n > LIMITS.items) return `At most ${LIMITS.items} clips in a sequence.`
  for (const g of linkGroups.values()) {
    if (new Set(g.kinds).size !== g.kinds.length || g.media.size !== 1) return 'Linked clips must share one file, one clip per track kind.'
  }
  return null
}

/** Drop transitions that no longer sit on a cut (after a move or trim). */
function dropBrokenTransitions(doc: Timeline): number {
  let dropped = 0
  for (const t of editTracks(doc)) {
    sortItems(t)
    const g = grid(t, doc)
    const items = t.items as Item[]
    items.forEach((it, i) => {
      if (!it.transition_in) return
      const prev = items[i - 1]
      if (!prev || itemFrames(prev, g)[1] !== itemFrames(it, g)[0]) { it.transition_in = null; dropped += 1 }
    })
  }
  return dropped
}

function finish(doc: Timeline, media: Map<string, MediaInfo>, select?: string[], note?: string): EditResult {
  const dropped = dropBrokenTransitions(doc)
  const err = check(doc, media)
  if (err) return { ok: false, error: err }
  const n = dropped ? `${note ? `${note} ` : ''}${dropped} transition${dropped > 1 ? 's were' : ' was'} removed because the clips no longer meet.` : note
  return { ok: true, doc, select, ...(n ? { note: n } : {}) }
}

function lockedTrackOf(doc: Timeline, ids: Set<string>): string | null {
  for (const t of editTracks(doc)) if (t.locked && (t.items as Item[]).some((i) => ids.has(i.id))) return t.name
  return null
}

/** Refuse when any of `ids` sits on a locked track. The message says so when
 *  the locked clip is only affected because it is linked to `direct`. */
function refuseLocked(doc: Timeline, ids: Set<string>, direct: Iterable<string>): EditResult | null {
  const name = lockedTrackOf(doc, ids)
  if (!name) return null
  if (lockedTrackOf(doc, new Set(direct)) != null) return { ok: false, error: `“${name}” is locked.` }
  return { ok: false, error: `“${name}” is locked, and a linked clip is on it. Unlock the track or unlink the clips first.` }
}

// ── commands ───────────────────────────────────────────────────────────────

function defaultTrack<K extends 'video' | 'audio'>(doc: Timeline, kind: K, prefer?: string): EditTrack | undefined {
  const ts = editTracks(doc).filter((t) => t.kind === kind && !t.locked)
  if (prefer) { const p = ts.find((t) => t.id === prefer); if (p) return p }
  if (kind === 'audio') return ts.find((t) => (t as AudioTrack).role === 'dialogue') ?? ts[0]
  return ts[0]
}

/**
 * Add a media item at `startUs` (frame-snapped). A video with sound gets a
 * linked audio clip on a dialogue track. If the spot is taken on any target
 * track, the clip goes to the first place after it that is free on all of them
 * — nothing is ever overwritten.
 */
export function addClip(doc0: Timeline, m: MediaInfo, startUs: number, media: Map<string, MediaInfo>,
  opts: { videoTrack?: string; audioTrack?: string; videoOnly?: boolean } = {}): EditResult {
  const doc = clone(doc0)
  const fps = doc.settings.fps
  const len0 = m.media_type === 'image' ? STILL_DEFAULT_US : (m.duration_us ?? 0)
  if (len0 <= 0) return { ok: false, error: 'This file has no length.' }
  const wantVideo = m.media_type === 'image' || (m.media_type === 'video' && m.has_video)
  const wantAudio = m.has_audio && m.media_type !== 'image' && !(opts.videoOnly && wantVideo)
  const vt = wantVideo ? defaultTrack(doc, 'video', opts.videoTrack) : undefined
  const at = wantAudio ? defaultTrack(doc, 'audio', opts.audioTrack) : undefined
  if (wantVideo && !vt) return { ok: false, error: 'There is no unlocked video track.' }
  if (wantAudio && !at) {
    // Never drop a file's sound silently: the picture alone is only added
    // when the user explicitly asks for it (opts.videoOnly).
    if (!wantVideo) return { ok: false, error: 'There is no unlocked audio track.' }
    return { ok: false, code: 'no_audio_track',
      error: 'This video has sound, but every audio track is locked. Unlock an audio track, or add the picture only.' }
  }
  const out = m.media_type === 'image' ? STILL_DEFAULT_US : len0
  const len = itemLen({ in_us: 0, out_us: out, speed: 1 })
  const targets = [vt, at].filter(Boolean) as EditTrack[]
  let start = toFrame(startUs, fps)
  for (let guard = 0; guard < 5000; guard++) {
    const blockers = targets.flatMap((t) => (t.items as Item[]).filter((i) => {
      const g = grid(t, doc)
      const [a, b] = itemFrames(i, g)
      return frameOf(start, g) < b && a < frameOf(start + len, g)
    }))
    if (!blockers.length) break
    start = toFrame(Math.max(...blockers.map(itemEnd)), fps)   // the frame where the last blocker ends
  }
  const taken = allIds(doc)
  const link = vt && at ? newId('l', taken) : null
  const base = { media_id: m.id, link, start_us: start, in_us: 0, out_us: out, speed: 1, effects: [], transition_in: null }
  const select: string[] = []
  if (vt) {
    const id = newId('c', taken)
    ;(vt.items as VideoItem[]).push({ ...base, id, fit: 'contain', transform: { scale: 1, x: 0, y: 0, rotate: 0 },
      crop: { l: 0, t: 0, r: 0, b: 0 }, opacity: 1 })
    sortItems(vt); select.push(id)
  }
  if (at) {
    const id = newId('c', taken)
    ;(at.items as AudioItem[]).push({ ...base, id, gain_db: 0, muted: false, fade_in_us: 0, fade_out_us: 0 })
    sortItems(at); select.push(id)
  }
  const facts = new Map(media)
  facts.set(m.id, m)
  return finish(doc, facts, select, start !== toFrame(startUs, fps) ? 'Placed after the clips already there.' : undefined)
}

/** Append after the last clip of the sequence. */
export function appendClip(doc: Timeline, m: MediaInfo, media: Map<string, MediaInfo>, opts: { videoOnly?: boolean } = {}): EditResult {
  const end = editTracks(doc).reduce((mx, t) => Math.max(mx, ...(t.items as Item[]).map(itemEnd)), 0)
  return addClip(doc, m, end, media, opts)
}

/**
 * Move clips (and their linked clips) by `deltaUs`, optionally to another
 * track of the same kind: `trackShift` moves the dragged clip (ids[0]) that
 * many tracks along among tracks of its kind; linked clips of the other kind
 * stay on their track. Refused if anything would overlap.
 */
export function moveClips(doc0: Timeline, ids: string[], deltaUs: number, media: Map<string, MediaInfo>, trackShift = 0): EditResult {
  const doc = clone(doc0)
  const moving = withLinked(doc, ids)
  const refused = refuseLocked(doc, moving, ids)
  if (refused) return refused
  const fps = doc.settings.fps
  const minStart = Math.min(...[...moving].map((id) => findItem(doc, id)!.item.start_us))
  const delta = Math.max(-minStart, toFrame(minStart + deltaUs, fps) - minStart)   // nothing before 0
  const primaryKind = findItem(doc, ids[0]!)?.track.kind
  const picked: { item: Item; from: EditTrack }[] = []
  for (const t of editTracks(doc)) {
    const keep: Item[] = []
    for (const it of t.items as Item[]) {
      if (moving.has(it.id)) picked.push({ item: it, from: t })
      else keep.push(it)
    }
    ;(t as { items: Item[] }).items = keep
  }
  for (const { item, from } of picked) {
    item.start_us = item.start_us + delta
    let dest = from
    if (trackShift && from.kind === primaryKind) {
      const same = editTracks(doc).filter((t) => t.kind === from.kind)
      const idx = same.indexOf(from) + trackShift
      const cand = same[Math.max(0, Math.min(same.length - 1, idx))]!
      if (cand.locked) return { ok: false, error: `“${cand.name}” is locked.` }
      dest = cand
    }
    ;(dest.items as Item[]).push(item)
  }
  editTracks(doc).forEach(sortItems)
  return finish(doc, media, [...moving])
}

/**
 * Trim one edge of a clip to `edgeUs` (frame-snapped), with its linked clips.
 * Start edge: start and in point move together (the picture stays in place).
 * Clamped to the source file and to the neighbouring clips.
 */
export function trimClip(doc0: Timeline, id: string, edge: 'start' | 'end', edgeUs: number, media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const group = withLinked(doc, [id])
  const refused = refuseLocked(doc, group, [id])
  if (refused) return refused
  const main = findItem(doc, id)
  if (!main) return { ok: false, error: 'Clip not found.' }
  const fps = doc.settings.fps
  const one = frameUs(fps)
  let target = toFrame(edgeUs, fps)
  // Limits common to every clip of the group.
  for (const gid of group) {
    const { track, item } = findItem(doc, gid)!
    const m = media.get(item.media_id)
    const srcLen = m?.media_type === 'image' ? Infinity : (m?.duration_us ?? Infinity)
    const others = (track.items as Item[]).filter((i) => !group.has(i.id))
    if (edge === 'start') {
      const prevEnd = Math.max(0, ...others.filter((i) => itemEnd(i) <= item.start_us).map(itemEnd))
      const earliestBySource = m?.media_type === 'image' ? 0 : item.start_us - Math.floor(item.in_us / item.speed)
      target = Math.max(target, prevEnd, earliestBySource, 0)
      target = Math.min(target, itemEnd(item) - one)
    } else {
      const nextStart = Math.min(Infinity, ...others.filter((i) => i.start_us >= itemEnd(item)).map((i) => i.start_us))
      const latestBySource = item.start_us + Math.floor((srcLen - item.in_us) / item.speed)
      target = Math.min(target, nextStart, latestBySource)
      target = Math.max(target, item.start_us + one)
    }
  }
  // Land on the frame grid without crossing the limits: round the start up
  // and the end down to a frame boundary.
  {
    let f = frameOf(target, fps)
    if (edge === 'start' && timeOf(f, fps) < target) f += 1
    if (edge === 'end' && timeOf(f, fps) > target) f -= 1
    target = timeOf(f, fps)
  }
  for (const gid of group) {
    const { item } = findItem(doc, gid)!
    const m = media.get(item.media_id)
    if (edge === 'start') {
      const d = target - item.start_us
      if (m?.media_type === 'image') { item.out_us = Math.max(1, item.out_us - d) }
      else { item.in_us = Math.max(0, item.in_us + Math.round(d * item.speed)) }
      item.start_us = target
    } else {
      item.out_us = item.in_us + Math.round((target - item.start_us) * item.speed)
    }
    if ('fade_in_us' in item) clampFades(item)
  }
  editTracks(doc).forEach(sortItems)
  return finish(doc, media, [id])
}

function clampFades(a: AudioItem) {
  const len = itemLen(a)
  a.fade_in_us = Math.min(a.fade_in_us, len)
  a.fade_out_us = Math.min(a.fade_out_us, Math.max(0, len - a.fade_in_us))
}

/**
 * Split clips at `atUs` (frame-snapped): the given clips (with linked ones),
 * or every clip under the playhead on unlocked tracks when `ids` is empty.
 * Right halves of a linked pair stay linked to each other. Refused as a whole
 * when a clip that must be cut with them (a linked partner under the cut) is
 * on a locked track.
 */
export function splitAt(doc0: Timeline, atUs: number, ids: string[], media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const fps = doc.settings.fps
  const at = toFrame(atUs, fps)
  const taken = allIds(doc)
  const cuts = (t: EditTrack, it: Item) => {
    const g = grid(t, doc)
    const [s, e] = itemFrames(it, g)
    const cut = frameOf(at, g)
    return cut > s && cut < e
  }
  const picked: string[] = []
  for (const t of editTracks(doc)) for (const it of t.items as Item[]) {
    if (cuts(t, it) && (ids.length ? ids.includes(it.id) : !t.locked)) picked.push(it.id)
  }
  // Linked partners under the cut are split too, so they must be unlocked.
  const linked = withLinked(doc, ids.length ? ids : picked)
  const chosen = new Set<string>()
  for (const t of editTracks(doc)) for (const it of t.items as Item[]) if (linked.has(it.id) && cuts(t, it)) chosen.add(it.id)
  const refused = refuseLocked(doc, chosen, ids.length ? ids : picked)
  if (refused) return refused
  const newLinks = new Map<string, string>()
  const created: string[] = []
  for (const t of editTracks(doc)) {
    const add: Item[] = []
    for (const it of t.items as Item[]) {
      if (!chosen.has(it.id)) continue
      const m = media.get(it.media_id)
      const offset = at - it.start_us
      const right = structuredClone(it) as Item
      right.id = newId('c', taken)
      right.start_us = at
      right.transition_in = null
      if (m?.media_type === 'image') {
        right.out_us = it.out_us - offset
        it.out_us = offset
      } else {
        const srcCut = it.in_us + Math.round(offset * it.speed)
        right.in_us = srcCut
        it.out_us = srcCut
      }
      if (it.link) {
        if (!newLinks.has(it.link)) newLinks.set(it.link, newId('l', taken))
        right.link = newLinks.get(it.link)!
      }
      if ('fade_in_us' in it && 'fade_in_us' in right) {
        ;(it as AudioItem).fade_out_us = 0
        ;(right as AudioItem).fade_in_us = 0
        clampFades(it as AudioItem); clampFades(right as AudioItem)
      }
      add.push(right)
      created.push(right.id)
    }
    ;(t.items as Item[]).push(...add)
    sortItems(t)
  }
  if (!created.length) return { ok: false, error: 'There is no clip under the playhead to split.' }
  // A right half whose partner was not cut (the partner ends before the cut)
  // has nothing to stay linked to.
  const members = new Map<string, number>()
  for (const t of editTracks(doc)) for (const i of t.items as Item[]) if (i.link) members.set(i.link, (members.get(i.link) ?? 0) + 1)
  for (const t of editTracks(doc)) for (const i of t.items as Item[]) if (i.link && members.get(i.link) === 1 && created.includes(i.id)) i.link = null
  return finish(doc, media, created)
}

/** Delete clips (and linked ones) and leave the gap. */
export function liftDelete(doc0: Timeline, ids: string[], media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const gone = withLinked(doc, ids)
  const refused = refuseLocked(doc, gone, ids)
  if (refused) return refused
  for (const t of editTracks(doc)) (t as { items: Item[] }).items = (t.items as Item[]).filter((i) => !gone.has(i.id))
  return finish(doc, media, [])
}

/**
 * Delete clips (and linked ones) and close the gap: on each track that lost a
 * clip, the clips after it move left by its length. Other tracks are not
 * moved (there is no sync lock in this version).
 */
export function rippleDelete(doc0: Timeline, ids: string[], media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const gone = withLinked(doc, ids)
  const refused = refuseLocked(doc, gone, ids)
  if (refused) return refused
  for (const t of editTracks(doc)) {
    const removed = (t.items as Item[]).filter((i) => gone.has(i.id)).map((i) => [i.start_us, itemEnd(i)] as const)
    if (!removed.length) continue
    const keep = (t.items as Item[]).filter((i) => !gone.has(i.id))
    for (const it of keep) {
      const shift = removed.filter(([, e]) => e <= it.start_us).reduce((s, [a, e]) => s + (e - a), 0)
      it.start_us = toFrame(it.start_us - shift, doc.settings.fps)
    }
    ;(t as { items: Item[] }).items = keep
    sortItems(t)
  }
  return finish(doc, media, [])
}

/** Link one video clip and one audio clip of the same file. */
export function linkClips(doc0: Timeline, ids: string[], media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const found = ids.map((id) => findItem(doc, id)).filter(Boolean) as { track: EditTrack; item: Item }[]
  const v = found.filter((f) => f.track.kind === 'video'), a = found.filter((f) => f.track.kind === 'audio')
  if (found.length !== 2 || v.length !== 1 || a.length !== 1) return { ok: false, error: 'Select one video clip and one audio clip to link.' }
  if (v[0]!.item.media_id !== a[0]!.item.media_id) return { ok: false, error: 'Only clips from the same file can be linked.' }
  const refused = refuseLocked(doc, new Set(ids), ids)
  if (refused) return refused
  if (v[0]!.item.link && v[0]!.item.link === a[0]!.item.link) return { ok: false, error: 'These clips are already linked.' }
  if (v[0]!.item.link || a[0]!.item.link) return { ok: false, error: 'One of these clips is already linked to another clip. Unlink it first.' }
  const link = newId('l', allIds(doc))
  v[0]!.item.link = link; a[0]!.item.link = link
  return finish(doc, media, ids)
}

export function unlinkClips(doc0: Timeline, ids: string[], media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const group = withLinked(doc, ids)
  const refused = refuseLocked(doc, group, ids)
  if (refused) return refused
  let n = 0
  for (const id of group) { const f = findItem(doc, id); if (f?.item.link) { f.item.link = null; n += 1 } }
  if (!n) return { ok: false, error: 'These clips are not linked.' }
  return finish(doc, media, ids)
}

export type ClipPatch = Partial<Pick<AudioItem, 'gain_db' | 'muted' | 'fade_in_us' | 'fade_out_us'>
  & Pick<VideoItem, 'opacity' | 'fit'> & { speed: number }>

/** Clip controls. A speed change keeps the start and changes the length (and
 *  applies to linked clips too, so picture and sound stay together). */
export function setClipProps(doc0: Timeline, id: string, patch: ClipPatch, media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const main = findItem(doc, id)
  if (!main) return { ok: false, error: 'Clip not found.' }
  // A speed change applies to linked clips too, so all of them must be unlocked.
  const group = patch.speed != null ? withLinked(doc, [id]) : new Set([id])
  const refused = refuseLocked(doc, group, [id])
  if (refused) return refused
  for (const gid of group) {
    const { item } = findItem(doc, gid)!
    if (patch.speed != null) {
      if (media.get(item.media_id)?.media_type === 'image') return { ok: false, error: 'A still image always plays at normal speed.' }
      item.speed = Math.min(4, Math.max(0.25, Math.round(patch.speed * 100) / 100))
    }
    if ('gain_db' in item) {
      if (patch.gain_db != null) item.gain_db = Math.min(24, Math.max(-60, patch.gain_db))
      if (patch.muted != null) item.muted = patch.muted
      if (patch.fade_in_us != null) item.fade_in_us = toFrame(Math.max(0, patch.fade_in_us), doc.settings.fps)
      if (patch.fade_out_us != null) item.fade_out_us = toFrame(Math.max(0, patch.fade_out_us), doc.settings.fps)
      clampFades(item)
    } else {
      if (patch.opacity != null) item.opacity = Math.min(1, Math.max(0, patch.opacity))
      if (patch.fit != null) item.fit = patch.fit
    }
  }
  return finish(doc, media, [id])
}

export function setTrackProps(doc0: Timeline, trackId: string, patch: Partial<{ hidden: boolean; locked: boolean; muted: boolean; solo: boolean; gain_db: number; name: string }>): Timeline {
  const doc = clone(doc0)
  doc.tracks = doc.tracks.map((t) => {
    if (t.id !== trackId) return t
    const n = { ...t, ...patch } as Track
    if (n.kind === 'audio' && patch.gain_db != null) n.gain_db = Math.min(12, Math.max(-60, patch.gain_db))
    return n
  })
  return doc
}

/** Add an empty video track (on top of the other video tracks) or audio track. */
export function addTrack(doc0: Timeline, kind: 'video' | 'audio'): EditResult {
  const doc = clone(doc0)
  const n = doc.tracks.filter((t) => t.kind === kind).length
  if (n >= LIMITS[`${kind}_tracks`]) return { ok: false, error: `At most ${LIMITS[`${kind}_tracks`]} ${kind} tracks.` }
  const id = newId('t', allIds(doc))
  if (kind === 'video') {
    const t: VideoTrack = { id, kind: 'video', name: `Video ${n + 1}`, hidden: false, locked: false, items: [] }
    doc.tracks.splice(0, 0, t)                  // upper video tracks are drawn on top
  } else {
    const t: AudioTrack = { id, kind: 'audio', name: `Audio ${n + 1}`, role: 'other', gain_db: 0, muted: false, solo: false,
      locked: false, duck: null, items: [] }
    const lastAudio = doc.tracks.map((x) => x.kind).lastIndexOf('audio')
    doc.tracks.splice(lastAudio + 1, 0, t)
  }
  return { ok: true, doc }
}

/** Remove an empty track (never the last one of its kind; caption tracks too, M6). */
export function removeTrack(doc0: Timeline, trackId: string): EditResult {
  const t = doc0.tracks.find((x) => x.id === trackId)
  if (!t) return { ok: false, error: 'Track not found.' }
  if (t.locked) return { ok: false, error: `“${t.name}” is locked.` }
  if (t.kind === 'caption' ? t.cues.length : t.items.length) return { ok: false, error: 'Only an empty track can be removed.' }
  if (doc0.tracks.filter((x) => x.kind === t.kind).length < 2) return { ok: false, error: `A sequence keeps at least one ${t.kind} track.` }
  const doc = clone(doc0)
  doc.tracks = doc.tracks.filter((x) => x.id !== trackId)
  return { ok: true, doc }
}

// ── snapping ───────────────────────────────────────────────────────────────

/** Candidate snap times: 0, the playhead, markers and every clip edge
 *  (except the clips being dragged). */
export function snapPoints(doc: Timeline, exclude: Set<string>, playheadUs: number): number[] {
  const pts = new Set<number>([0, playheadUs])
  for (const t of editTracks(doc)) for (const i of t.items as Item[]) {
    if (exclude.has(i.id)) continue
    pts.add(i.start_us); pts.add(itemEnd(i))
  }
  for (const t of doc.tracks) if (t.kind === 'caption') for (const c of t.cues) { pts.add(c.start_us); pts.add(c.end_us) }
  doc.markers.forEach((m) => pts.add(m.at_us))
  return [...pts]
}

/** The nearest snap point within `thresholdUs` of any of `edges`, as the
 *  delta to apply, or null. */
export function snapDelta(edges: number[], points: number[], thresholdUs: number): { delta: number; at: number } | null {
  let best: { delta: number; at: number } | null = null
  for (const e of edges) for (const p of points) {
    const d = p - e
    if (Math.abs(d) <= thresholdUs && (!best || Math.abs(d) < Math.abs(best.delta))) best = { delta: d, at: p }
  }
  return best
}

export function sequenceEnd(doc: Timeline): number {
  let end = 0
  for (const t of doc.tracks) {
    if (t.kind === 'caption') t.cues.forEach((c) => { end = Math.max(end, c.end_us) })
    else (t.items as Item[]).forEach((i) => { end = Math.max(end, itemEnd(i)) })
  }
  return end
}

/** Sequence length exactly as the server computes it (a partial last frame
 *  counts as a whole frame). */
export function sequenceDurationUs(doc: Timeline): number {
  const end = sequenceEnd(doc)
  if (!end) return 0
  const fps = doc.settings.fps
  let f = frameOf(end, fps)
  if (timeOf(f, fps) < end) f += 1
  return timeOf(f, fps)
}

// ── M6 / S1: keyboard nudges, exact times, track management, box selection ─

/** Caption cues among `ids`, with their track. */
function findCues(doc: Timeline, ids: Set<string>) {
  const out: { track: Extract<Track, { kind: 'caption' }>; cue: Extract<Track, { kind: 'caption' }>['cues'][number] }[] = []
  for (const t of doc.tracks) if (t.kind === 'caption') for (const c of t.cues) if (ids.has(c.id)) out.push({ track: t, cue: c })
  return out
}

export type NudgeStep = { frames: number } | { seconds: number }

/**
 * Move the selected clips (with their linked clips) and captions by whole
 * frames or seconds. One delta is applied to everything, so their relative
 * positions never change. Refused as a whole (nothing moves) when anything is
 * on a locked track, would start before 0, or would overlap.
 */
export function nudge(doc0: Timeline, ids: string[], step: NudgeStep, media: Map<string, MediaInfo>): EditResult {
  const doc = clone(doc0)
  const fps = doc.settings.fps
  const clipIds = withLinked(doc, ids.filter((id) => findItem(doc, id)))
  const cues = findCues(doc, new Set(ids))
  if (!clipIds.size && !cues.length) return { ok: false, error: 'Select clips or captions to nudge.' }
  const refused = refuseLocked(doc, clipIds, ids)
  if (refused) return refused
  const lockedCue = cues.find((c) => c.track.locked)
  if (lockedCue) return { ok: false, error: `“${lockedCue.track.name}” is locked.` }
  const starts = [...[...clipIds].map((id) => findItem(doc, id)!.item.start_us), ...cues.map((c) => c.cue.start_us)]
  const minStart = Math.min(...starts)
  const d = 'frames' in step
    ? timeOf(frameOf(minStart, fps) + step.frames, fps) - minStart
    : toFrame(minStart + step.seconds * 1_000_000, fps) - minStart
  if (minStart + d < 0) return { ok: false, error: 'Nothing can move before the start of the sequence.' }
  if (d === 0) return { ok: false, error: 'Nothing to move.' }
  for (const id of clipIds) findItem(doc, id)!.item.start_us += d
  for (const { cue } of cues) { cue.start_us += d; cue.end_us += d }
  editTracks(doc).forEach(sortItems)
  for (const t of doc.tracks) if (t.kind === 'caption') t.cues.sort((a, b) => a.start_us - b.start_us || a.end_us - b.end_us)
  return finish(doc, media, ids)
}

/**
 * Set a clip's exact timeline start, or its in or out point in the file
 * (Clip inspector time fields: the keyboard alternative to dragging). Linked
 * clips change by the same amount. Start keeps the length; in and out keep the
 * start and change the length. Times land on the sequence frame grid.
 */
export function setItemTimes(doc0: Timeline, id: string, t: { start_us?: number; in_us?: number; out_us?: number },
  media: Map<string, MediaInfo>): EditResult {
  const found = findItem(doc0, id)
  if (!found) return { ok: false, error: 'Clip not found.' }
  const fps = doc0.settings.fps
  if (t.start_us != null) {
    if (!(t.start_us >= 0)) return { ok: false, error: 'A clip cannot start before 0.' }
    const d = toFrame(t.start_us, fps) - found.item.start_us
    if (d === 0) return { ok: false, error: 'The clip already starts there.' }
    // The selection stays as it is (moveClips would select the linked partner too, which swaps the
    // inspector for the multi-clip view and drops the keyboard focus out of the time field).
    const r = moveClips(doc0, [id], d, media)
    return r.ok ? { ...r, select: undefined } : r
  }
  const doc = clone(doc0)
  const group = withLinked(doc, [id])
  const refused = refuseLocked(doc, group, [id])
  if (refused) return refused
  const main = findItem(doc, id)!.item
  if (media.get(main.media_id)?.media_type === 'image' && t.in_us != null) return { ok: false, error: 'A still image always starts at 0.' }
  const edge: 'in_us' | 'out_us' = t.in_us != null ? 'in_us' : 'out_us'
  const want = t[edge]
  if (want == null || !Number.isFinite(want)) return { ok: false, error: 'Enter a time.' }
  if (want < 0) return { ok: false, error: 'A time in the file cannot be negative.' }
  const d = toFrame(want, fps) - main[edge]
  if (d === 0) return { ok: false, error: 'Nothing changed.' }
  for (const gid of group) {
    const { item } = findItem(doc, gid)!
    item[edge] += d
    if (item.out_us - item.in_us <= 0) return { ok: false, error: 'The in point must be before the out point.' }
    if ('fade_in_us' in item) clampFades(item)
  }
  return finish(doc, media)
}

/** Same-kind neighbour of a track in the given direction (−1 = up). */
function neighbourOf(doc: Timeline, trackId: string, dir: -1 | 1): number | null {
  const i = doc.tracks.findIndex((t) => t.id === trackId)
  if (i < 0) return null
  const kind = doc.tracks[i]!.kind
  for (let j = i + dir; j >= 0 && j < doc.tracks.length; j += dir) if (doc.tracks[j]!.kind === kind) return j
  return null
}

/**
 * Move a track up or down among the tracks of its kind (for video, up = drawn
 * on top). A locked track is never reordered, and neither is a locked
 * neighbour it would swap with.
 */
export function moveTrack(doc0: Timeline, trackId: string, dir: -1 | 1): EditResult {
  const i = doc0.tracks.findIndex((t) => t.id === trackId)
  const t = doc0.tracks[i]
  if (!t) return { ok: false, error: 'Track not found.' }
  if (t.locked) return { ok: false, error: `“${t.name}” is locked, so it cannot be moved. Unlock it first.` }
  const j = neighbourOf(doc0, trackId, dir)
  if (j == null) return { ok: false, error: `“${t.name}” is already the ${dir < 0 ? 'top' : 'bottom'} ${t.kind} track.` }
  const other = doc0.tracks[j]!
  if (other.locked) return { ok: false, error: `“${other.name}” is locked, so the tracks cannot swap places.` }
  const doc = clone(doc0)
  ;[doc.tracks[i], doc.tracks[j]] = [doc.tracks[j]!, doc.tracks[i]!]
  return { ok: true, doc }
}

/** Track names follow the server's text rule: control and format characters
 *  removed, trimmed, 1–60 characters (code points). Allowed on locked tracks. */
export function cleanName(raw: string): string {
  return raw.replace(/\r\n/g, '\n').replace(/\p{C}/gu, '').trim()
}

export function renameTrack(doc0: Timeline, trackId: string, raw: string): EditResult {
  const t = doc0.tracks.find((x) => x.id === trackId)
  if (!t) return { ok: false, error: 'Track not found.' }
  const name = cleanName(raw)
  const n = [...name].length
  if (n < 1 || n > 60) return { ok: false, error: 'A track name has 1 to 60 characters.' }
  if (name === t.name) return { ok: false, error: 'The name is unchanged.' }
  const doc = clone(doc0)
  doc.tracks = doc.tracks.map((x) => (x.id === trackId ? { ...x, name } : x))
  return { ok: true, doc }
}

export const AUDIO_ROLES = ['dialogue', 'music', 'effects', 'other'] as const

export function setTrackRole(doc0: Timeline, trackId: string, role: AudioTrack['role']): EditResult {
  const t = doc0.tracks.find((x) => x.id === trackId)
  if (!t || t.kind !== 'audio') return { ok: false, error: 'Only an audio track has a role.' }
  if (!AUDIO_ROLES.includes(role)) return { ok: false, error: 'Unknown role.' }
  if (t.role === role) return { ok: false, error: 'The role is unchanged.' }
  if (t.duck?.under === role) return { ok: false, error: 'A track cannot be lowered under its own role. Change its ducking first.' }
  const doc = clone(doc0)
  doc.tracks = doc.tracks.map((x) => (x.id === trackId ? { ...x, role } as Track : x))
  return { ok: true, doc }
}

/**
 * Box selection (pure geometry over times, so clips scrolled out of view or
 * not drawn by the virtualised timeline are included): every clip and cue on
 * the given tracks whose span touches [t0, t1].
 */
export function boxSelect(doc: Timeline, t0: number, t1: number, trackIds: string[]): string[] {
  const a = Math.min(t0, t1), b = Math.max(t0, t1)
  const want = new Set(trackIds)
  const out: string[] = []
  for (const t of doc.tracks) {
    if (!want.has(t.id)) continue
    if (t.kind === 'caption') { for (const c of t.cues) if (c.start_us <= b && c.end_us >= a) out.push(c.id) }
    else for (const i of t.items as Item[]) if (i.start_us <= b && itemEnd(i) >= a) out.push(i.id)
  }
  return out
}

/** Every clip and cue (Ctrl+A). */
export function allSelectable(doc: Timeline): string[] {
  return doc.tracks.flatMap((t) => (t.kind === 'caption' ? t.cues.map((c) => c.id) : (t.items as Item[]).map((i) => i.id)))
}
