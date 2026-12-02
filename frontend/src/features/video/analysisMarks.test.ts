import { describe, expect, it } from 'vitest'
import type { VideoAnalysis } from '../../types/video'
import { markGeometry, marksFromAnalysis } from './analysisMarks'

const a = (findings: VideoAnalysis['findings']): VideoAnalysis => ({
  analyzer_version: 1, media_id: 'm', duration_s: 20, speech_engine: 'energy', ran_on: { picture: 'proxy', sound: 'original' },
  measurements: {}, findings, summary: { issues: 0, major: 0, minor: 0, headline: '' }, timings: {}, note: '',
})
const f = (id: string, severity: 'major' | 'minor' | 'info' | 'good', ranges: [number, number][]) =>
  ({ id, category: 'picture' as const, severity, title: id, detail: '', ranges, range_count: ranges.length, metric: {}, confidence: 0.8 })

describe('analysis marks on clips', () => {
  it('keeps ranged findings, drops whole-file ones, short pauses and good findings', () => {
    const m = marksFromAnalysis(a([f('black', 'major', [[8, 11.5]]), f('too_quiet', 'major', [[0, 20]]),
      f('silence', 'info', [[2, 2.6]]), f('picture_ok', 'good', []), f('scenes', 'info', [[5, 5]]), f('dead_air', 'major', [[8, 10]])]))
    expect(m.map((x) => [x.id, x.on, x.point])).toEqual([['black', 'video', false], ['scenes', 'video', true], ['dead_air', 'both', false]])
    expect(marksFromAnalysis(null)).toEqual([])
    const sil = marksFromAnalysis(a([f('silence', 'minor', [[1, 1.8], [8, 11.5], [19, 20]])]))
    expect(sil.map((x) => [x.start_s, x.end_s])).toEqual([[8, 11.5]])      // short pauses are not marked
  })
  it('maps source time through the in point and speed, and clips to the clip', () => {
    const [black] = marksFromAnalysis(a([f('black', 'major', [[8, 11.5]])]))
    // clip shows source 6–16 s at 2× speed: 8 s → 1 s into the clip; 40 px/s
    expect(markGeometry(black!, { in_us: 6e6, out_us: 16e6, speed: 2 }, 40, 200)).toEqual({ left: 40, width: 70 })
    // a clip that ends at source 9 s shows only 8–9 s
    expect(markGeometry(black!, { in_us: 0, out_us: 9e6, speed: 1 }, 10, 90)).toEqual({ left: 80, width: 10 })
    // outside the clip
    expect(markGeometry(black!, { in_us: 12e6, out_us: 16e6, speed: 1 }, 10, 40)).toBeNull()
    const [cut] = marksFromAnalysis(a([f('scenes', 'info', [[5, 5]])]))
    expect(markGeometry(cut!, { in_us: 0, out_us: 10e6, speed: 1 }, 10, 100)).toEqual({ left: 50, width: 2 })
    expect(markGeometry(cut!, { in_us: 6e6, out_us: 10e6, speed: 1 }, 10, 40)).toBeNull()
  })
})
