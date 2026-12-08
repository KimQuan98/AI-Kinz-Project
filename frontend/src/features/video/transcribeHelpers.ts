// Pure helpers of the transcription panel (M6 S4; unit-tested).
import type { Media } from '../../types/api'
import type { AudioTrack, LanguageCheck, Timeline } from '../../types/video'

/** Shown in the Generate captions dialog before captions are applied (S4 review §5). */
export const CLIP_MOVE_WARNING = 'Generated captions are placed at their current timeline positions. If you move or trim the source clips afterwards, the captions will not automatically follow them. Arrange your clips before generating captions.'

export function clock(s: number): string {
  const t = Math.max(0, Math.floor(s))
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`
}

let names: Intl.DisplayNames | null = null
export function languageName(code: string): string {
  try {
    names ??= new Intl.DisplayNames(['en'], { type: 'language' })
    const n = names.of(code === 'jw' ? 'jv' : code)
    return n && n !== code ? `${n} (${code})` : code
  } catch { return code }
}

/** The language's English name alone ("Chinese"), or the code. */
export function languageLabel(code: string): string {
  const n = languageName(code)
  return n.endsWith(` (${code})`) ? n.slice(0, -(code.length + 3)) : code
}

export interface LanguageNotice { kind: 'mismatch' | 'uncertain'; detected: string; text: string }

/** The warning for a transcript whose spoken language was chosen and does
 *  not match what the check heard (S4 review §2). A definite warning only
 *  for status "mismatch"; "uncertain" is worded as a possibility. */
export function languageNotice(c: LanguageCheck | undefined): LanguageNotice | null {
  if (!c || !c.detected || (c.status !== 'mismatch' && c.status !== 'uncertain')) return null
  const chosen = languageLabel(c.requested)
  const heard = `${languageLabel(c.detected)} (${c.detected}${c.probability != null ? `, ${Math.round(c.probability * 100)}%` : ''})`
  if (c.status === 'mismatch') {
    return { kind: 'mismatch', detected: c.detected,
      text: `You selected ${chosen}, but the speech appears to be ${heard}. Transcribing with the wrong language may produce incorrect text and unreliable word timings.` }
  }
  return { kind: 'uncertain', detected: c.detected,
    text: `The speech may be ${heard} rather than ${chosen}, but the check is not confident enough to be sure. If the text looks wrong, try the other language or Detect automatically.` }
}

/** The (audio track, file) pairs a transcript can be placed on: every file
 *  with sound that has a clip on an audio track of the sequence. */
export function transcribeSources(doc: Timeline, media: Media[]): { key: string; track: AudioTrack; media: Media }[] {
  const out: { key: string; track: AudioTrack; media: Media }[] = []
  for (const t of doc.tracks) {
    if (t.kind !== 'audio') continue
    const seen = new Set<string>()
    for (const it of t.items) {
      if (seen.has(it.media_id)) continue
      seen.add(it.media_id)
      const m = media.find((x) => x.id === it.media_id)
      if (m && m.has_audio && (m.media_type === 'video' || m.media_type === 'audio')) out.push({ key: `${t.id}|${m.id}`, track: t, media: m })
    }
  }
  return out
}

/** Where a moment of the file plays on the timeline (first clip that shows
 *  it, first loop pass), or null when no clip of that track shows it. */
export function timelineUsOf(track: AudioTrack, mediaId: string, sourceS: number): number | null {
  const src = Math.round(sourceS * 1_000_000)
  for (const it of [...track.items].sort((a, b) => a.start_us - b.start_us)) {
    if (it.media_id !== mediaId || src < it.in_us || src >= it.out_us) continue
    return it.start_us + Math.round((src - it.in_us) / (it.speed || 1))
  }
  return null
}
