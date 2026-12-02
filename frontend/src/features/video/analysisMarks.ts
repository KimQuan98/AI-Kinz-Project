// Analysis findings drawn on timeline clips (plan M4: "findings on the
// timeline"). Pure and unit-tested: findings are in SOURCE seconds; a clip
// shows the part of each range between its in and out points, mapped through
// its speed.
import type { AnalysisFinding, FindingSeverity, VideoAnalysis } from '../../types/video'

export interface ClipMark {
  id: string
  title: string
  severity: FindingSeverity
  on: 'video' | 'audio' | 'both'
  start_s: number
  end_s: number
  point: boolean                       // a moment (scene cut), not a range
}

/** Silences shorter than this are normal pauses; only longer ones are marked
 *  (the analyser's LONG_SILENCE_S). */
export const LONG_SILENCE_S = 2.0

const ON: Record<string, ClipMark['on']> = {
  black: 'video', frozen: 'video', shake: 'video', scenes: 'video',
  silence: 'audio', clipping: 'audio', level_jumps: 'audio', dead_air: 'both',
}

/** The marks worth drawing: findings with real time ranges (not whole-file
 *  measurements such as loudness or noise). Short pauses are left out. */
export function marksFromAnalysis(a: VideoAnalysis | null | undefined): ClipMark[] {
  if (!a) return []
  const out: ClipMark[] = []
  for (const f of a.findings as AnalysisFinding[]) {
    const on = ON[f.id]
    if (!on || f.severity === 'good') continue
    if (f.id === 'silence' && f.severity === 'info') continue
    const point = f.id === 'scenes'
    for (const [s, e] of f.ranges) {
      if (!point && e <= s) continue
      if (f.id === 'silence' && e - s < LONG_SILENCE_S) continue
      if (!point && s <= 0.001 && e >= a.duration_s - 0.001 && f.id !== 'silence') continue   // whole file
      out.push({ id: f.id, title: f.title, severity: f.severity, on, start_s: s, end_s: point ? s : e, point })
    }
  }
  return out
}

/** Where a mark sits inside a clip, in px from the clip's left edge, or null
 *  when it is outside the clip's in/out range. */
export function markGeometry(m: ClipMark, it: { in_us: number; out_us: number; speed: number }, pps: number,
  clipWidthPx: number): { left: number; width: number } | null {
  const s = Math.max(m.start_s * 1e6, it.in_us)
  const e = m.point ? s : Math.min(m.end_s * 1e6, it.out_us)
  if (m.point ? (m.start_s * 1e6 < it.in_us || m.start_s * 1e6 >= it.out_us) : e <= s) return null
  const left = ((s - it.in_us) / it.speed / 1e6) * pps
  const width = m.point ? 2 : Math.max(2, ((e - s) / it.speed / 1e6) * pps)
  if (left >= clipWidthPx) return null
  return { left, width: Math.min(width, clipWidthPx - left) }
}
