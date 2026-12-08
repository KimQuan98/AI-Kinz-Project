// Pure helpers of the transcription panel (M6 S4; unit-tested).
import type { Media } from '../../types/api'
import type { AudioTrack, Timeline } from '../../types/video'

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
