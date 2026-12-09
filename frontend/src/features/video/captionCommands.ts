// Caption editing commands (PHASE3_M6_PLAN.md §3.3). Pure, like commands.ts:
// a document in, a new document (or the reason it cannot be done) out.
//
// Rules mirror studio_api/video/timeline.py (the authority on every save):
//   * cues last at least 0.2 s (no maximum of their own: M6 amendment A1), never overlap on a track, end by 4 h
//   * text: control and format characters removed, ≤ 500 code points, ≤ 3 lines,
//     never empty (Delete removes a cue)
//   * at most 4 caption tracks and 10,000 cues
// Times land on the sequence frame grid. A locked track refuses every edit.
// Text is only ever split between grapheme clusters.
import { canonicalLanguage, validLanguage } from './captionLanguages'
import type { Anchor, CaptionCue, CaptionTrack, CuePos, Timeline, TrackPos } from '../../types/video'
import { allIds, type EditResult, MAX_DURATION_US, newId, toFrame } from './commands'
import { clusters, nearestSplit } from './captionRules'
import { frameOf, timeOf } from './time'

export const CUE_MIN_US = 200_000
export const CUE_DEFAULT_US = 2_000_000
export const CAPTION_LIMITS = { tracks: 4, cues: 10_000, text: 500, lines: 3 }
export const DEFAULT_CUE_TEXT = 'New caption'

export interface CaptionStyle {
  font: CaptionFont; size: number; color: string; outline: string; outline_px: number
  bold: boolean; box: boolean; box_color: string; box_opacity: number; position: 'top' | 'middle' | 'bottom'
  margin_v: number; max_chars_per_line: number
  /** The track's position (owner amendment A3): absent = the style's place. Not in DEFAULT_STYLE. */
  pos?: TrackPos
}
export const DEFAULT_STYLE: CaptionStyle = {
  font: 'Inter', size: 54, color: '#FFFFFF', outline: '#000000', outline_px: 3, bold: false, box: false,
  box_color: '#000000', box_opacity: 0.6, position: 'bottom', margin_v: 60, max_chars_per_line: 42,
}
/** The bundled caption fonts, in menu order (timeline.FONTS; assets/fonts/fonts.json). Inter is the default. */
export const CAPTION_FONTS = ['Inter', 'Roboto', 'Open Sans', 'Lato', 'Montserrat', 'Poppins', 'Nunito Sans', 'Noto Sans',
  'Oswald', 'Merriweather', 'Playfair Display', 'Noto Sans SC'] as const
export type CaptionFont = typeof CAPTION_FONTS[number]
export type FontGroup = 'Sans-serif' | 'Condensed / display' | 'Serif' | 'CJK'
export const FONT_GROUPS: FontGroup[] = ['Sans-serif', 'Condensed / display', 'Serif', 'CJK']
export const FONT_CHOICES: { value: CaptionFont; label: string; group: FontGroup }[] = [
  ...(['Inter', 'Roboto', 'Open Sans', 'Lato', 'Montserrat', 'Poppins', 'Nunito Sans', 'Noto Sans'] as const)
    .map((f) => ({ value: f, label: f, group: 'Sans-serif' as const })),
  { value: 'Oswald', label: 'Oswald', group: 'Condensed / display' },
  { value: 'Merriweather', label: 'Merriweather', group: 'Serif' },
  { value: 'Playfair Display', label: 'Playfair Display', group: 'Serif' },
  { value: 'Noto Sans SC', label: 'Noto Sans SC (Simplified Chinese)', group: 'CJK' },
]
/** Schema ranges (timeline._caption_style). */
export const STYLE_RANGES = { size: [12, 200], outline_px: [0, 12], box_opacity: [0, 1], margin_v: [0, 1000], max_chars_per_line: [16, 80] } as const
const COLOR = /^#[0-9A-Fa-f]{6}$/

export const styleOf = (t: CaptionTrack): CaptionStyle => ({ ...DEFAULT_STYLE, ...(t.style as Partial<CaptionStyle>) })
export const captionTracks = (doc: Timeline) => doc.tracks.filter((t): t is CaptionTrack => t.kind === 'caption')

const clone = (d: Timeline): Timeline => structuredClone(d)
const sortCues = (t: CaptionTrack) => t.cues.sort((a, b) => a.start_us - b.start_us || a.end_us - b.end_us || (a.id < b.id ? -1 : 1))
const snap = (doc: Timeline, us: number) => toFrame(us, doc.settings.fps)
const cps = (s: string) => [...s].length                                  // code points, like Python len()

function track(doc: Timeline, id: string): CaptionTrack | null {
  return captionTracks(doc).find((t) => t.id === id) ?? null
}

function cueTrack(doc: Timeline, cueId: string): { track: CaptionTrack; cue: CaptionCue; index: number } | null {
  for (const t of captionTracks(doc)) {
    const index = t.cues.findIndex((c) => c.id === cueId)
    if (index >= 0) return { track: t, cue: t.cues[index]!, index }
  }
  return null
}

const locked = (t: CaptionTrack): EditResult => ({ ok: false, error: `“${t.name}” is locked.` })

/** The timeline text rule: control/format characters removed (bidi overrides
 *  included), CRLF → LF, trimmed. Returns the text or the reason it is refused. */
export function cleanCueText(raw: string): { text: string } | { error: string } {
  const text = raw.replace(/\r\n?/g, '\n').replace(/[^\n\P{C}]/gu, '').trim()
  if (!text) return { error: 'A caption needs text. Use Delete to remove it.' }
  if (cps(text) > CAPTION_LIMITS.text) return { error: `A caption has at most ${CAPTION_LIMITS.text} characters.` }
  if (text.split('\n').length > CAPTION_LIMITS.lines) return { error: 'A caption has at most 3 lines.' }
  return { text }
}

/** Why the cue times are refused on this track, or null. */
function timesError(t: CaptionTrack, id: string | null, s: number, e: number): string | null {
  if (s < 0 || e > MAX_DURATION_US) return 'Captions must stay between 0 and 4 hours.'
  if (e - s < CUE_MIN_US) return 'A caption lasts at least 0.2 s.'
  const hit = t.cues.find((c) => c.id !== id && c.start_us < e && s < c.end_us)
  return hit ? 'Captions cannot overlap.' : null
}

const countCues = (doc: Timeline) => captionTracks(doc).reduce((n, t) => n + t.cues.length, 0)

/** A new cue at `atUs` (2 s, shortened to the gap); refused inside another cue
 *  or where the gap is under 0.2 s. */
export function addCue(doc0: Timeline, trackId: string, atUs: number, text = DEFAULT_CUE_TEXT): EditResult {
  const t0 = track(doc0, trackId)
  if (!t0) return { ok: false, error: 'Caption track not found.' }
  if (t0.locked) return locked(t0)
  if (countCues(doc0) >= CAPTION_LIMITS.cues) return { ok: false, error: `At most ${CAPTION_LIMITS.cues.toLocaleString()} captions in a sequence.` }
  const clean = cleanCueText(text)
  if ('error' in clean) return { ok: false, error: clean.error }
  const at = snap(doc0, atUs)
  if (t0.cues.some((c) => c.start_us <= at && at < c.end_us)) return { ok: false, error: 'A caption is already showing at the playhead.' }
  const prevEnd = Math.max(0, ...t0.cues.filter((c) => c.end_us <= at).map((c) => c.end_us))
  const nextStart = Math.min(MAX_DURATION_US, ...t0.cues.filter((c) => c.start_us > at).map((c) => c.start_us))
  let s = at, e = Math.min(snap(doc0, at + CUE_DEFAULT_US), nextStart)
  if (e - s < CUE_MIN_US) { s = Math.max(prevEnd, snap(doc0, nextStart - CUE_DEFAULT_US)); e = nextStart }
  if (e - s < CUE_MIN_US) return { ok: false, error: 'There is no room for a caption here (less than 0.2 s between captions).' }
  const doc = clone(doc0)
  const t = track(doc, trackId)!
  const id = newId('q', allIds(doc))
  t.cues.push({ id, start_us: s, end_us: e, text: clean.text })
  sortCues(t)
  return { ok: true, doc, select: [id] }
}

export function deleteCues(doc0: Timeline, ids: string[]): EditResult {
  const set = new Set(ids)
  const hit = captionTracks(doc0).filter((t) => t.cues.some((c) => set.has(c.id)))
  if (!hit.length) return { ok: false, error: 'Select captions to delete.' }
  const lk = hit.find((t) => t.locked)
  if (lk) return locked(lk)
  const doc = clone(doc0)
  for (const t of captionTracks(doc)) t.cues = t.cues.filter((c) => !set.has(c.id))
  return { ok: true, doc, select: [] }
}

export function setCueText(doc0: Timeline, id: string, raw: string): EditResult {
  const f = cueTrack(doc0, id)
  if (!f) return { ok: false, error: 'Caption not found.' }
  if (f.track.locked) return locked(f.track)
  const clean = cleanCueText(raw)
  if ('error' in clean) return { ok: false, error: clean.error }
  if (clean.text === f.cue.text) return { ok: true, doc: doc0 }
  const doc = clone(doc0)
  cueTrack(doc, id)!.cue.text = clean.text
  return { ok: true, doc }
}

/** Move a caption in the video frame (owner request before S5): `pos` is the centre of its text block as
 *  fractions of the frame, kept in 0 … 1 and rounded to 1/10,000; null puts it back in the place its
 *  track style gives it. Only the position changes: text, times and track stay as they are. The same
 *  place (or none, twice) is no edit. */
export function setCuePosition(doc0: Timeline, id: string, pos: CuePos | null): EditResult {
  const f = cueTrack(doc0, id)
  if (!f) return { ok: false, error: 'Caption not found.' }
  if (f.track.locked) return locked(f.track)
  const clamp = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 10_000) / 10_000
  if (pos && !(Number.isFinite(pos.x) && Number.isFinite(pos.y))) return { ok: false, error: 'That is not a place in the frame.' }
  const next = pos ? { x: clamp(pos.x), y: clamp(pos.y) } : null
  const cur = f.cue.pos ?? null
  if (next === null ? cur === null : cur !== null && cur.x === next.x && cur.y === next.y) return { ok: true, doc: doc0 }
  const doc = clone(doc0)
  const g = cueTrack(doc, id)!
  if (next) g.cue.pos = next
  else delete g.cue.pos
  return { ok: true, doc }
}

/** Where a caption is placed: its own position (centred on it), else its track's Caption position (with
 *  its anchor), else null (the style's place: Bottom / Middle / Top and the vertical margin). */
export const resolvedPos = (t: CaptionTrack, c: CaptionCue): TrackPos | null => c.pos ?? styleOf(t).pos ?? null

/** Side margin of the presets, as in the ASS style (captions.SIDE_MARGIN): 5% of the width. */
export const SIDE_MARGIN = 0.05
/** The nine Caption position presets, in grid order (top row first). */
export const PRESETS: { anchor: Anchor; label: string }[] = [
  { anchor: 7, label: 'Top left' }, { anchor: 8, label: 'Top centre' }, { anchor: 9, label: 'Top right' },
  { anchor: 4, label: 'Middle left' }, { anchor: 5, label: 'Centre' }, { anchor: 6, label: 'Middle right' },
  { anchor: 1, label: 'Bottom left' }, { anchor: 2, label: 'Bottom centre' }, { anchor: 3, label: 'Bottom right' },
]
const r4 = (v: number) => Math.round(Math.min(1, Math.max(0, v)) * 10_000) / 10_000
export const anchorOf = (p: TrackPos | null | undefined): Anchor => p?.anchor ?? 5

/** A preset's position: the caption block's corner, edge or centre (`anchor`) at the side margin (5% of
 *  the width) and the style's vertical margin, so a caption narrower than the safe area stays inside the
 *  frame whatever its length or number of lines. */
export function presetPos(anchor: Anchor, style: CaptionStyle, seqH: number): TrackPos {
  const col = (anchor - 1) % 3, row = anchor >= 7 ? 0 : anchor >= 4 ? 1 : 2
  const mv = seqH > 0 ? style.margin_v / seqH : 0
  const p: TrackPos = { x: r4([SIDE_MARGIN, 0.5, 1 - SIDE_MARGIN][col]!), y: r4([mv, 0.5, 1 - mv][row]!) }
  if (anchor !== 5) p.anchor = anchor
  return p
}

/** Where the style puts captions without a Caption position, as a preset position: Bottom = bottom
 *  centre, Middle = centre, Top = top centre, at the style's vertical margin (exactly the style place). */
export function defaultPos(style: CaptionStyle, seqH: number): TrackPos {
  return presetPos(style.position === 'top' ? 8 : style.position === 'middle' ? 5 : 2, style, seqH)
}

const samePos = (a: TrackPos | null, b: TrackPos | null) =>
  a === null || b === null ? a === b : a.x === b.x && a.y === b.y && anchorOf(a) === anchorOf(b)

/** The track's Caption position (owner amendment A3), one edit: every caption of the track is placed at
 *  `pos` (frame fractions; `anchor` = which point of the caption block sits there, centre if absent), and
 *  individual positions on the track are cleared so no caption stays behind. `null` restores the style's
 *  place for every caption of the track (the track position and all individual positions removed). Text,
 *  times, durations and tracks are unchanged. Nothing to change = no edit. */
export function setTrackPosition(doc0: Timeline, trackId: string, pos: TrackPos | null): EditResult {
  const t0 = track(doc0, trackId)
  if (!t0) return { ok: false, error: 'Caption track not found.' }
  if (t0.locked) return locked(t0)
  if (pos && !(Number.isFinite(pos.x) && Number.isFinite(pos.y))) return { ok: false, error: 'That is not a place in the frame.' }
  if (pos?.anchor !== undefined && !(Number.isInteger(pos.anchor) && pos.anchor >= 1 && pos.anchor <= 9)) return { ok: false, error: 'That is not a place in the frame.' }
  let next: TrackPos | null = null
  if (pos) {
    next = { x: r4(pos.x), y: r4(pos.y) }
    if (pos.anchor !== undefined && pos.anchor !== 5) next.anchor = pos.anchor
  }
  if (samePos(styleOf(t0).pos ?? null, next) && !t0.cues.some((c) => c.pos)) return { ok: true, doc: doc0 }
  const doc = clone(doc0)
  const t = track(doc, trackId)!
  const style = { ...t.style }
  if (next) style.pos = next
  else delete style.pos
  t.style = style
  for (const c of t.cues) delete c.pos
  return { ok: true, doc }
}

/** The Caption position section: the position shared by the sequence's unlocked caption tracks. `pos` is
 *  their common track position (null when none is set), `mixed` is true when they differ. */
export function sequencePosition(doc: Timeline): { pos: TrackPos | null; mixed: boolean; locked: number; own: number } {
  const all = captionTracks(doc)
  const open = all.filter((t) => !t.locked)
  const key = (t: CaptionTrack) => { const p = styleOf(t).pos; return p ? `${p.x},${p.y},${anchorOf(p)}` : '' }
  const keys = new Set(open.map(key))
  const first = open[0] ? styleOf(open[0]).pos ?? null : null
  return { pos: keys.size === 1 ? first : null, mixed: keys.size > 1, locked: all.length - open.length,
    own: open.reduce((n, t) => n + t.cues.filter((c) => c.pos).length, 0) }
}

/** Caption position for the whole sequence, one edit: every unlocked caption track gets the track position
 *  (setTrackPosition: its captions' own places are cleared too); `null` restores the style place on all of
 *  them. Locked tracks are left as they are. Nothing to change = no edit. */
export function setSequencePosition(doc0: Timeline, pos: TrackPos | null): EditResult {
  const open = captionTracks(doc0).filter((t) => !t.locked)
  if (!open.length) return { ok: false, error: captionTracks(doc0).length ? 'Every caption track is locked.' : 'There are no caption tracks.' }
  let doc = doc0
  for (const t of open) {
    const r = setTrackPosition(doc, t.id, pos)
    if (!r.ok) return r
    doc = r.doc
  }
  return { ok: true, doc }
}

/** Exact times (frame-snapped): at least 0.2 s, within 0 … 4 h, no overlap. */
export function setCueTimes(doc0: Timeline, id: string, startUs: number, endUs: number): EditResult {
  const f = cueTrack(doc0, id)
  if (!f) return { ok: false, error: 'Caption not found.' }
  if (f.track.locked) return locked(f.track)
  const s = snap(doc0, startUs), e = snap(doc0, endUs)
  const err = timesError(f.track, id, s, e)
  if (err) return { ok: false, error: err }
  const doc = clone(doc0)
  const g = cueTrack(doc, id)!
  g.cue.start_us = s; g.cue.end_us = e
  sortCues(g.track)
  return { ok: true, doc }
}

/** Lane drag: move the cue or one edge by `deltaUs`, clamped by its neighbours
 *  (cues never overlap), the 0.2 s minimum and 0 … 4 h; frame-snapped. */
export function dragCue(doc0: Timeline, id: string, mode: 'move' | 'start' | 'end', deltaUs: number): EditResult {
  const f = cueTrack(doc0, id)
  if (!f) return { ok: false, error: 'Caption not found.' }
  if (f.track.locked) return locked(f.track)
  const prev = f.track.cues[f.index - 1], next = f.track.cues[f.index + 1]
  const lo = prev ? prev.end_us : 0, hi = next ? next.start_us : MAX_DURATION_US
  const { start_us: s0, end_us: e0 } = f.cue
  let s = s0, e = e0
  if (mode === 'move') {
    const dur = e0 - s0
    s = Math.min(Math.max(snap(doc0, s0 + deltaUs), lo), hi - dur)
    e = s + dur
  } else if (mode === 'start') {
    s = Math.min(Math.max(snap(doc0, s0 + deltaUs), lo), e0 - CUE_MIN_US)
  } else {
    e = Math.max(Math.min(snap(doc0, e0 + deltaUs), hi), s0 + CUE_MIN_US)
  }
  if (timesError(f.track, id, s, e)) return { ok: false, error: 'There is no room to move this caption there.' }
  if (s === s0 && e === e0) return { ok: true, doc: doc0 }
  const doc = clone(doc0)
  const g = cueTrack(doc, id)!
  g.cue.start_us = s; g.cue.end_us = e
  return { ok: true, doc }
}

/** Where the text of a cue splits: at the caret (moved to the nearest cluster
 *  boundary), else at the word boundary nearest the time-proportional
 *  position, else (no spaces, e.g. CJK) at the nearest cluster boundary. */
export function splitText(text: string, fraction: number, caret?: number | null): [string, string] | null {
  if (caret != null) {
    const at = nearestSplit(text, caret)
    const a = text.slice(0, at).trim(), b = text.slice(at).trim()
    if (a && b) return [a, b]
    // a caret at the very start or end (e.g. just after typing) gives an empty part: split by time instead
  }
  const target = Math.round(text.length * Math.min(1, Math.max(0, fraction)))
  const spaces: number[] = []
  for (let i = 0; i < text.length; i++) if (text[i] === ' ' || text[i] === '\n') spaces.push(i)
  const at = spaces.length ? spaces.reduce((b, i) => (Math.abs(i - target) < Math.abs(b - target) ? i : b), spaces[0]!)
    : nearestSplit(text, target)
  const a = text.slice(0, at).trim(), b = text.slice(at).trim()
  return a && b ? [a, b] : null
}

/** Split a cue at `atUs` (the playhead if it is inside, else the middle).
 *  Each part keeps ≥ 0.2 s; the text splits as `splitText` says. */
export function splitCue(doc0: Timeline, id: string, atUs: number | null, caret?: number | null): EditResult {
  const f = cueTrack(doc0, id)
  if (!f) return { ok: false, error: 'Caption not found.' }
  if (f.track.locked) return locked(f.track)
  const { start_us: s, end_us: e } = f.cue
  const inside = atUs != null && atUs > s && atUs < e
  let at = snap(doc0, inside ? atUs! : s + (e - s) / 2)
  if (!inside && (at - s < CUE_MIN_US || e - at < CUE_MIN_US)) {
    const fps = doc0.settings.fps                                          // middle frame boundary
    at = timeOf(Math.round((frameOf(s, fps) + frameOf(e, fps)) / 2), fps)
  }
  if (at - s < CUE_MIN_US || e - at < CUE_MIN_US) return { ok: false, error: 'Each part of a split caption lasts at least 0.2 s.' }
  if (countCues(doc0) >= CAPTION_LIMITS.cues) return { ok: false, error: `At most ${CAPTION_LIMITS.cues.toLocaleString()} captions in a sequence.` }
  const parts = splitText(f.cue.text, (at - s) / (e - s), caret)
  if (!parts) return { ok: false, error: 'This caption’s text is too short to split.' }
  const doc = clone(doc0)
  const g = cueTrack(doc, id)!
  const nid = newId('q', allIds(doc))
  g.cue.end_us = at; g.cue.text = parts[0]
  // The second part stays where the caption was moved to (if it was).
  g.track.cues.splice(g.index + 1, 0, { id: nid, start_us: at, end_us: e, text: parts[1], ...(g.cue.pos ? { pos: { ...g.cue.pos } } : {}) })
  return { ok: true, doc, select: [id, nid] }
}

/** Merge a cue with the next one on its track (any length; ≤ 3 lines, ≤ 500 characters). */
export function mergeWithNext(doc0: Timeline, id: string): EditResult {
  const f = cueTrack(doc0, id)
  if (!f) return { ok: false, error: 'Caption not found.' }
  if (f.track.locked) return locked(f.track)
  const next = f.track.cues[f.index + 1]
  if (!next) return { ok: false, error: 'This is the last caption on the track.' }
  const la = f.cue.text.split('\n'), lb = next.text.split('\n')
  const text = la.length + lb.length <= 2 ? `${f.cue.text}\n${next.text}` : `${f.cue.text} ${next.text}`
  const clean = cleanCueText(text)
  if ('error' in clean) return { ok: false, error: `The merged caption is too long: ${clean.error}` }
  const doc = clone(doc0)
  const g = cueTrack(doc, id)!
  g.cue.end_us = next.end_us; g.cue.text = clean.text
  g.track.cues.splice(g.index + 1, 1)
  return { ok: true, doc, select: [id] }
}

export interface NewCue { start_us: number; end_us: number; text: string }

function checkIncoming(cues: NewCue[]): string | null {
  for (const c of cues) {
    const clean = cleanCueText(c.text)
    if ('error' in clean) return clean.error
    if (c.end_us - c.start_us < CUE_MIN_US) return 'A caption lasts at least 0.2 s.'
    if (c.start_us < 0 || c.end_us > MAX_DURATION_US) return 'Captions must stay between 0 and 4 hours.'
  }
  const sorted = [...cues].sort((a, b) => a.start_us - b.start_us)
  for (let i = 1; i < sorted.length; i++) if (sorted[i]!.start_us < sorted[i - 1]!.end_us) return 'The new captions overlap each other.'
  return null
}

/** Replace every cue of the track (or only those inside [a, b)) with `cues`
 *  (generation and import: one edit). */
export function replaceCues(doc0: Timeline, trackId: string, cues: NewCue[], range?: [number, number]): EditResult {
  const t0 = track(doc0, trackId)
  if (!t0) return { ok: false, error: 'Caption track not found.' }
  if (t0.locked) return locked(t0)
  const err = checkIncoming(cues)
  if (err) return { ok: false, error: err }
  const kept = range ? t0.cues.filter((c) => !(c.start_us >= range[0] && c.end_us <= range[1])) : []
  if (countCues(doc0) - t0.cues.length + kept.length + cues.length > CAPTION_LIMITS.cues) {
    return { ok: false, error: `At most ${CAPTION_LIMITS.cues.toLocaleString()} captions in a sequence.` }
  }
  const doc = clone(doc0)
  const t = track(doc, trackId)!
  const ids = allIds(doc)
  const added = cues.map((c) => ({ id: newId('q', ids), start_us: c.start_us, end_us: c.end_us, text: (cleanCueText(c.text) as { text: string }).text }))
  t.cues = [...kept, ...added]
  sortCues(t)
  for (let i = 1; i < t.cues.length; i++) if (t.cues[i]!.start_us < t.cues[i - 1]!.end_us) return { ok: false, error: 'The new captions overlap captions outside the range.' }
  return { ok: true, doc, select: [] }
}

/** Add imported cues shifted by `offsetUs`; any overlap with existing cues is
 *  listed and the whole import refused. */
export function addCuesAtOffset(doc0: Timeline, trackId: string, cues: NewCue[], offsetUs: number): EditResult & { overlaps?: string[] } {
  const t0 = track(doc0, trackId)
  if (!t0) return { ok: false, error: 'Caption track not found.' }
  const shifted = cues.map((c) => ({ ...c, start_us: snap(doc0, c.start_us + offsetUs), end_us: snap(doc0, c.end_us + offsetUs) }))
  const clash = shifted.filter((c) => t0.cues.some((x) => x.start_us < c.end_us && c.start_us < x.end_us))
  if (clash.length) {
    const fmt = (us: number) => `${Math.floor(us / 60e6)}:${String(Math.floor(us / 1e6) % 60).padStart(2, '0')}`
    const list = clash.slice(0, 5).map((c) => `${fmt(c.start_us)}–${fmt(c.end_us)}`)
    return { ok: false, error: `${clash.length} imported caption${clash.length === 1 ? '' : 's'} would overlap existing captions (${list.join(', ')}${clash.length > 5 ? ', …' : ''}). Nothing was added.`, overlaps: list }
  }
  const all = [...t0.cues.map((c) => ({ start_us: c.start_us, end_us: c.end_us, text: c.text })), ...shifted]
  const r = replaceCues(doc0, trackId, all)
  if (!r.ok) return r
  // Existing cues keep their ids, and their place in the frame if they were moved.
  const t = track(r.doc, trackId)!
  for (const c of t.cues) {
    const old = t0.cues.find((x) => x.start_us === c.start_us && x.end_us === c.end_us && x.text === c.text)
    if (old) { c.id = old.id; if (old.pos) c.pos = { ...old.pos } }
  }
  return r
}

/** A new caption track (at most 4), after the other caption tracks. */
export function addCaptionTrack(doc0: Timeline): EditResult {
  const n = captionTracks(doc0).length
  if (n >= CAPTION_LIMITS.tracks) return { ok: false, error: `At most ${CAPTION_LIMITS.tracks} caption tracks.` }
  const doc = clone(doc0)
  const id = newId('t', allIds(doc))
  const t: CaptionTrack = { id, kind: 'caption', name: `Captions ${n + 1}`, language: 'en', hidden: false, locked: false,
    style: { ...DEFAULT_STYLE }, cues: [] }
  const last = doc.tracks.map((x) => x.kind).lastIndexOf('caption')
  doc.tracks.splice(last >= 0 ? last + 1 : doc.tracks.length, 0, t)
  return { ok: true, doc, note: `Added “${t.name}”.` }
}

/** Change caption style fields (validated against the schema's ranges). */
export function setCaptionStyle(doc0: Timeline, trackId: string, patch: Partial<CaptionStyle>): EditResult {
  const t0 = track(doc0, trackId)
  if (!t0) return { ok: false, error: 'Caption track not found.' }
  if (t0.locked) return locked(t0)
  for (const [k, v] of Object.entries(patch)) {
    const r = STYLE_RANGES[k as keyof typeof STYLE_RANGES]
    if (r && (typeof v !== 'number' || !Number.isFinite(v) || v < r[0] || v > r[1])) return { ok: false, error: `${k.replace(/_/g, ' ')} must be between ${r[0]} and ${r[1]}.` }
    if (['color', 'outline', 'box_color'].includes(k) && !COLOR.test(String(v))) return { ok: false, error: 'Colours look like #RRGGBB.' }
    if (k === 'font' && !FONT_CHOICES.some((f) => f.value === v)) return { ok: false, error: 'Choose one of the bundled fonts.' }
  }
  const doc = clone(doc0)
  const t = track(doc, trackId)!
  t.style = { ...styleOf(t), ...patch }
  for (const k of ['size', 'outline_px', 'margin_v', 'max_chars_per_line'] as const) t.style[k] = Math.round(Number(t.style[k]))
  return { ok: true, doc }
}

export function setCaptionLanguage(doc0: Timeline, trackId: string, raw: string): EditResult {
  const t0 = track(doc0, trackId)
  if (!t0) return { ok: false, error: 'Caption track not found.' }
  if (t0.locked) return locked(t0)
  const lang = canonicalLanguage(raw)
  if (!validLanguage(lang)) return { ok: false, error: 'Enter a standard language code, such as “fil”, “sw” or “pt-PT”.' }
  const doc = clone(doc0)
  track(doc, trackId)!.language = lang
  return { ok: true, doc }
}

/** The cue under `atUs` on a track, if any (Quick Preview overlay, list follow). */
export function cueAt(t: CaptionTrack, atUs: number): CaptionCue | null {
  let lo = 0, hi = t.cues.length - 1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    const c = t.cues[mid]!
    if (atUs < c.start_us) hi = mid - 1
    else if (atUs >= c.end_us) lo = mid + 1
    else return c
  }
  return null
}

export { clusters }
