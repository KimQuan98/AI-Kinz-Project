// M6 / S2: grapheme counting, reading-rule and font warnings (shared fixtures
// with pytest), caption editing commands, overlay geometry and the measured
// ASS→CSS ratios (PHASE3_M6_PLAN §3.1, §3.3, §4).
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { CaptionTrack, Timeline } from '../../types/video'
import { type EditResult, MAX_DURATION_US } from './commands'
import {
  CAPTION_LIMITS, CUE_MIN_US, DEFAULT_STYLE, addCaptionTrack, addCue, addCuesAtOffset, captionTracks, cleanCueText,
  cueAt, deleteCues, dragCue, mergeWithNext, replaceCues, setCaptionLanguage, setCaptionStyle, setCueText, setCueTimes,
  splitCue, splitText, styleOf,
} from './captionCommands'
import {
  type FontCoverage, FALLBACK_FONT, REGIONAL_LANGS, REGIONAL_WARNING, captionWarnings, clusters, cps, fontRuns, graphemeCount,
  isRegionalLang, lineCounts, nearestSplit, splitPoints,
} from './captionRules'
import { faceName, captionFontFamily } from './captionFonts'
import { ASS_TO_CSS, SIDE_MARGIN, overlayGeometry, overlayRuns, overlayStyles, visibleCaptions } from './overlayGeometry'

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url))
const read = (p: string) => JSON.parse(readFileSync(join(ROOT, p), 'utf-8'))
const corpus = read('tests/fixtures/captions/grapheme_corpus.json') as { cases: { name: string; text: string; count: number }[] }
const warnFx = read('tests/fixtures/captions/warnings.json') as {
  fallback: string; regional_langs: string[]; regional_warning: string; coverage: FontCoverage
  cases: { name: string; text: string; start_us: number; end_us: number; style: Record<string, string | number>; language: string; warnings: { code: string; message: string }[] }[]
}
const fontsJson = read('assets/fonts/fonts.json') as { families: { family: string; ass_to_css: number }[] }
const base = read('tests/fixtures/timeline/commands/base.json') as { timeline: Timeline }

const fresh = () => structuredClone(base.timeline)
const ok = (r: EditResult): Timeline => { if (!r.ok) throw new Error(`expected success, got: ${r.error}`); return r.doc }
const err = (r: EditResult): string => { if (r.ok) throw new Error('expected a refusal'); return r.error }
const cap = (doc: Timeline, i = 0) => captionTracks(doc)[i]!
const FRAME = 1_000_000 / 30
const onGrid = (us: number) => Math.abs(us / FRAME - Math.round(us / FRAME)) < 1e-3
/** A document whose caption track holds cues [s, e, text] (ids q1, q2, …). */
function withCues(...cues: [number, number, string][]): Timeline {
  const doc = fresh()
  cap(doc).cues = cues.map(([s, e, text], i) => ({ id: `q${i + 1}`, start_us: s, end_us: e, text }))
  return doc
}

describe('grapheme clusters agree with Python regex \\X (shared corpus)', () => {
  it('has the corpus', () => { expect(corpus.cases.length).toBeGreaterThanOrEqual(15) })
  for (const c of corpus.cases) {
    it(c.name, () => { expect(graphemeCount(c.text)).toBe(c.count) })
  }
  it('line counts and split points never cut a cluster', () => {
    expect(lineCounts('héllo\n中文')).toEqual([5, 2])
    const fam = '👨‍👩‍👧‍👦'
    const t = `a${fam}b`
    expect(splitPoints(t)).toEqual([0, 1, 1 + fam.length, 2 + fam.length])
    expect(nearestSplit(t, 3)).toBe(1)
    expect(nearestSplit(t, fam.length - 1)).toBe(1 + fam.length)
    expect(clusters('éx')).toEqual(['é', 'x'])
  })
})

describe('reading-rule and font warnings agree with the server (shared fixture)', () => {
  it('uses the same constants', () => {
    expect(warnFx.fallback).toBe(FALLBACK_FONT)
    expect(warnFx.regional_langs).toEqual(REGIONAL_LANGS)
    expect(warnFx.regional_warning).toBe(REGIONAL_WARNING)
  })
  for (const c of warnFx.cases) {
    it(c.name, () => {
      expect(captionWarnings(c.text, c.start_us, c.end_us, c.style, c.language, warnFx.coverage)).toEqual(c.warnings)
    })
  }
  it('regional languages', () => {
    for (const l of ['ja', 'ko', 'zh-TW', 'zh-HK', 'zh-Hant', 'ja-JP', 'ko-KR']) expect(isRegionalLang(l)).toBe(true)
    for (const l of ['en', 'zh', 'zh-CN', 'jam']) expect(isRegionalLang(l)).toBe(false)
  })
  it('fallback runs: style font, then Noto Sans SC, then not covered', () => {
    const cov: FontCoverage = { 'Inter': [[32, 32], [72, 72], [105, 105]], 'Noto Sans SC': [[0x4e2d, 0x4e2d], [0x6587, 0x6587]] }
    expect(fontRuns('Hi 中文ア', 'Inter', cov)).toEqual([['Hi ', 'Inter'], ['中文', 'Noto Sans SC'], ['ア', null]])
    expect(fontRuns('Hi', 'Inter', null)).toEqual([['Hi', 'Inter']])
  })
  it('cps rounds half up', () => {
    expect(cps('a'.repeat(17), 0, 1_000_000)).toBe(17)
    expect(cps('abc', 0, 2_000_000)).toBe(2)                              // 1.5 → 2
  })
})

describe('caption text rule', () => {
  it('removes control and format characters, keeps line breaks', () => {
    expect(cleanCueText(' a‮b\r\nc\u0007 ')).toEqual({ text: 'ab\nc' })
  })
  it('refuses empty, too long and too many lines', () => {
    expect(cleanCueText('  ​ ')).toHaveProperty('error')
    expect(cleanCueText('x'.repeat(CAPTION_LIMITS.text + 1))).toHaveProperty('error')
    expect(cleanCueText('a\nb\nc\nd')).toHaveProperty('error')
    expect(cleanCueText('x'.repeat(CAPTION_LIMITS.text))).toEqual({ text: 'x'.repeat(500) })
  })
})

describe('caption commands', () => {
  it('add at the playhead: 2 s, frame-snapped, shortened to the gap, refused inside a cue', () => {
    const d1 = ok(addCue(fresh(), 't_c1', 1_010_000))
    const c = cap(d1).cues[0]!
    expect(onGrid(c.start_us) && onGrid(c.end_us)).toBe(true)
    expect(c.end_us - c.start_us).toBe(2_000_000)
    expect(c.text).toBe('New caption')
    expect(err(addCue(d1, 't_c1', c.start_us + 100_000))).toMatch(/already showing/)
    const d2 = withCues([2_000_000, 3_000_000, 'b'])
    const r = cap(ok(addCue(d2, 't_c1', 1_000_000))).cues
    expect(r[0]).toMatchObject({ start_us: 1_000_000, end_us: 2_000_000 })
    const tight = withCues([0, 1_000_000, 'a'], [1_100_000, 3_000_000, 'b'])
    expect(err(addCue(tight, 't_c1', 1_000_000))).toMatch(/no room/)
  })
  it('delete, text and times', () => {
    const doc = withCues([0, 1_000_000, 'a'], [2_000_000, 3_000_000, 'b'])
    expect(cap(ok(deleteCues(doc, ['q1']))).cues.map((c) => c.id)).toEqual(['q2'])
    expect(err(deleteCues(doc, ['nope']))).toMatch(/Select/)
    expect(cap(ok(setCueText(doc, 'q1', 'hello‎'))).cues[0]!.text).toBe('hello')
    expect(err(setCueText(doc, 'q1', '   '))).toMatch(/needs text/)
    expect(setCueText(doc, 'q1', 'a')).toEqual({ ok: true, doc })
    const t = cap(ok(setCueTimes(doc, 'q2', 4_010_000, 5_000_000))).cues[1]!
    expect(onGrid(t.start_us)).toBe(true)
    expect(err(setCueTimes(doc, 'q2', 500_000, 2_500_000))).toMatch(/overlap/)
    expect(err(setCueTimes(doc, 'q2', 2_000_000, 2_100_000))).toMatch(/0\.2 s/)
    expect(cap(ok(setCueTimes(doc, 'q2', 4_000_000, 24_100_000))).cues[1]).toMatchObject({ start_us: 4_000_000, end_us: 24_100_000 })  // no 20 s maximum (A1)
    // re-sorted after a time change
    expect(cap(ok(setCueTimes(doc, 'q2', 5_000_000, 6_000_000))).cues.map((c) => c.id)).toEqual(['q1', 'q2'])
    const swapped = cap(ok(setCueTimes(withCues([0, 1_000_000, 'a'], [2_000_000, 3_000_000, 'b']), 'q1', 4_000_000, 5_000_000))).cues
    expect(swapped.map((c) => c.id)).toEqual(['q2', 'q1'])
  })
  it('lane drag clamps against neighbours and the duration limits', () => {
    const doc = withCues([0, 1_000_000, 'a'], [2_000_000, 3_000_000, 'b'], [4_000_000, 5_000_000, 'c'])
    expect(cap(ok(dragCue(doc, 'q2', 'move', -5_000_000))).cues[1]).toMatchObject({ start_us: 1_000_000, end_us: 2_000_000 })
    expect(cap(ok(dragCue(doc, 'q2', 'move', 5_000_000))).cues[1]).toMatchObject({ start_us: 3_000_000, end_us: 4_000_000 })
    expect(cap(ok(dragCue(doc, 'q2', 'start', 5_000_000))).cues[1]!.start_us).toBe(3_000_000 - CUE_MIN_US)
    expect(cap(ok(dragCue(doc, 'q2', 'end', 9_000_000))).cues[1]!.end_us).toBe(4_000_000)
    expect(cap(ok(dragCue(doc, 'q1', 'move', -1_000_000))).cues[0]!.start_us).toBe(0)
    const moved = cap(ok(dragCue(doc, 'q2', 'move', 123_456))).cues[1]!
    expect(onGrid(moved.start_us) && moved.end_us - moved.start_us === 1_000_000).toBe(true)
    const long = withCues([0, 1_000_000, 'a'])
    expect(cap(ok(dragCue(long, 'q1', 'end', 60_000_000))).cues[0]!.end_us).toBe(61_000_000)   // no 20 s maximum (A1)
    expect(dragCue(doc, 'q2', 'move', 0)).toEqual({ ok: true, doc })
  })
  it('split text: caret, nearest word, else nearest cluster (never inside one)', () => {
    expect(splitText('one two three four', 0.5)).toEqual(['one two', 'three four'])
    expect(splitText('one two three', 0, 5)).toEqual(['one t', 'wo three'])
    expect(splitText('中文字幕', 0.5)).toEqual(['中文', '字幕'])
    const fam = '👨‍👩‍👧‍👦'
    const parts = splitText(`${fam}${fam}`, 0.4)!
    expect(parts).toEqual([fam, fam])
    expect(splitText('é́', 0.5)).toBeNull()
    expect(splitText('x', 0.5)).toBeNull()
    // a caret at the start or end (just after typing) falls back to the time-proportional word split
    expect(splitText('one two three four', 0.5, 18)).toEqual(['one two', 'three four'])
    expect(splitText('one two three four', 0.5, 0)).toEqual(['one two', 'three four'])
  })
  it('split a cue at the playhead or the middle; each part ≥ 0.2 s', () => {
    const doc = withCues([0, 2_000_000, 'hello there world'])
    const d = ok(splitCue(doc, 'q1', 1_000_000))
    const cs = cap(d).cues
    expect(cs.map((c) => [c.start_us, c.end_us])).toEqual([[0, 1_000_000], [1_000_000, 2_000_000]])
    expect(cs.map((c) => c.text).join(' ')).toBe('hello there world')
    const mid = cap(ok(splitCue(doc, 'q1', null))).cues
    expect(mid[0]!.end_us).toBe(1_000_000)
    expect(err(splitCue(withCues([0, 300_000, 'a b']), 'q1', null))).toMatch(/0\.2 s/)
    expect(err(splitCue(withCues([0, 2_000_000, 'a']), 'q1', null))).toMatch(/too short/)
  })
  it('merge with the next cue', () => {
    const doc = withCues([0, 1_000_000, 'one'], [1_000_000, 2_000_000, 'two'])
    const m = cap(ok(mergeWithNext(doc, 'q1'))).cues
    expect(m).toEqual([{ id: 'q1', start_us: 0, end_us: 2_000_000, text: 'one\ntwo' }])
    const three = withCues([0, 1_000_000, 'a\nb'], [1_000_000, 2_000_000, 'c'])
    expect(cap(ok(mergeWithNext(three, 'q1'))).cues[0]!.text).toBe('a\nb c')
    expect(err(mergeWithNext(doc, 'q2'))).toMatch(/last caption/)
    expect(cap(ok(mergeWithNext(withCues([0, 15_000_000, 'a'], [15_000_000, 21_000_000, 'b']), 'q1'))).cues)
      .toEqual([{ id: 'q1', start_us: 0, end_us: 21_000_000, text: 'a\nb' }])                     // over 20 s is fine (A1)
  })
  it('replace and add at an offset (import)', () => {
    const doc = withCues([0, 1_000_000, 'old'], [5_000_000, 6_000_000, 'keep'])
    const inc = [{ start_us: 0, end_us: 1_000_000, text: 'new' }, { start_us: 1_000_000, end_us: 2_000_000, text: 'new2' }]
    expect(cap(ok(replaceCues(doc, 't_c1', inc))).cues.map((c) => c.text)).toEqual(['new', 'new2'])
    expect(cap(ok(replaceCues(doc, 't_c1', inc, [0, 3_000_000]))).cues.map((c) => c.text)).toEqual(['new', 'new2', 'keep'])
    expect(err(replaceCues(doc, 't_c1', [inc[0]!, { ...inc[1]!, start_us: 500_000 }]))).toMatch(/overlap each other/)
    const add = ok(addCuesAtOffset(doc, 't_c1', inc, 2_000_000))
    expect(cap(add).cues.map((c) => [c.id.startsWith('q') && c.text, c.start_us])).toEqual([['old', 0], ['new', 2_000_000], ['new2', 3_000_000], ['keep', 5_000_000]])
    expect(cap(add).cues[0]!.id).toBe('q1')
    const clash = addCuesAtOffset(doc, 't_c1', inc, 4_500_000)
    expect(clash.ok).toBe(false)
    expect(clash.overlaps).toEqual(['0:04–0:05', '0:05–0:06'])
  })
  it('caption tracks: at most 4, style ranges, language codes', () => {
    let doc = fresh()
    for (let i = 0; i < 3; i++) doc = ok(addCaptionTrack(doc))
    expect(captionTracks(doc).map((t) => t.name)).toEqual(['Captions', 'Captions 2', 'Captions 3', 'Captions 4'].map((n, i) => (i === 0 ? cap(doc).name : n)))
    expect(err(addCaptionTrack(doc))).toMatch(/At most 4/)
    expect(styleOf(cap(doc, 3))).toEqual(DEFAULT_STYLE)
    const s = styleOf(cap(ok(setCaptionStyle(doc, cap(doc).id, { size: 80.4, font: 'Noto Sans SC', box: true }))))
    expect([s.size, s.font, s.box]).toEqual([80, 'Noto Sans SC', true])
    expect(err(setCaptionStyle(doc, cap(doc).id, { size: 500 }))).toMatch(/between 12 and 200/)
    expect(err(setCaptionStyle(doc, cap(doc).id, { color: 'red' }))).toMatch(/#RRGGBB/)
    expect(err(setCaptionStyle(doc, cap(doc).id, { font: 'Arial' as never }))).toMatch(/bundled/)
    expect(cap(ok(setCaptionLanguage(doc, cap(doc).id, ' pt-BR '))).language).toBe('pt-BR')
    expect(err(setCaptionLanguage(doc, cap(doc).id, 'english'))).toMatch(/language code/)
  })
  it('a locked track refuses every edit', () => {
    const doc = withCues([0, 1_000_000, 'a b'], [1_000_000, 2_000_000, 'c'])
    ;(cap(doc) as CaptionTrack).locked = true
    for (const r of [addCue(doc, 't_c1', 5_000_000), deleteCues(doc, ['q1']), setCueText(doc, 'q1', 'x'), setCueTimes(doc, 'q1', 0, 900_000),
      dragCue(doc, 'q1', 'move', 1), splitCue(doc, 'q1', null), mergeWithNext(doc, 'q1'), replaceCues(doc, 't_c1', []),
      setCaptionStyle(doc, 't_c1', { bold: true }), setCaptionLanguage(doc, 't_c1', 'fr')]) {
      expect(err(r)).toMatch(/locked/)
    }
  })
  it('cueAt and the overlay pick the cue under the playhead on shown tracks', () => {
    const doc = withCues([0, 1_000_000, 'a'], [2_000_000, 3_000_000, 'b'])
    expect(cueAt(cap(doc), 2_000_000)?.id).toBe('q2')
    expect(cueAt(cap(doc), 1_000_000)).toBeNull()
    expect(visibleCaptions(doc, 500_000).map((v) => v.text)).toEqual(['a'])
    cap(doc).hidden = true
    expect(visibleCaptions(doc, 500_000)).toEqual([])
  })
})

describe('no per-caption maximum (M6 amendment A1): only 0.2 s, no overlap and 0 … 4 h', () => {
  const S = 1_000_000, H = 3600 * S
  const spans = (doc: Timeline) => cap(doc).cues.map((c) => [c.start_us, c.end_us])
  it('exact times of 20.1 s, 30 s, 2 min, 1 h and the whole 4 h are accepted, exactly as typed', () => {
    for (const len of [20.1 * S, 30 * S, 120 * S, 3600 * S, MAX_DURATION_US]) {
      const doc = ok(setCueTimes(withCues([0, 1_000_000, 'a']), 'q1', 0, len))
      expect(spans(doc)).toEqual([[0, len]])
      expect(onGrid(len)).toBe(true)
    }
    const mid = ok(setCueTimes(withCues([0, 1_000_000, 'a'], [3 * H, 3 * H + S, 'b']), 'q1', 10 * S, 10 * S + 90 * 60 * S))
    expect(spans(mid)).toEqual([[10 * S, 5_410 * S], [3 * H, 3 * H + S]])
  })
  it('the 0.2 s minimum, the 4 h limit and no overlap still refuse', () => {
    const doc = withCues([0, 1_000_000, 'a'], [100 * S, 101 * S, 'b'])
    expect(err(setCueTimes(doc, 'q1', 0, 166_667))).toMatch(/0\.2 s/)
    expect(cap(ok(setCueTimes(doc, 'q1', 0, 200_000))).cues[0]!.end_us).toBe(200_000)
    expect(err(setCueTimes(doc, 'q2', 100 * S, MAX_DURATION_US + FRAME))).toMatch(/4 hours/)
    expect(err(setCueTimes(doc, 'q1', 0, 100 * S + FRAME))).toMatch(/overlap/)
    expect(cap(ok(setCueTimes(doc, 'q1', 0, 100 * S))).cues[0]!.end_us).toBe(100 * S)     // touching is fine
  })
  it('lane drags lengthen a caption past 20 s, stopped only by a neighbour or 0 … 4 h', () => {
    const doc = withCues([10 * S, 11 * S, 'a'], [200 * S, 201 * S, 'b'])
    expect(spans(ok(dragCue(doc, 'q1', 'end', 59 * S)))[0]).toEqual([10 * S, 70 * S])
    expect(spans(ok(dragCue(doc, 'q1', 'end', 500 * S)))[0]).toEqual([10 * S, 200 * S])       // the neighbour clamps
    expect(spans(ok(dragCue(doc, 'q1', 'start', -60 * S)))[0]).toEqual([0, 11 * S])           // 0 clamps
    expect(spans(ok(dragCue(doc, 'q2', 'end', 5 * H)))[1]).toEqual([200 * S, MAX_DURATION_US])  // 4 h clamps
    const long = withCues([0, 30 * S, 'a'])
    expect(spans(ok(dragCue(long, 'q1', 'move', 10 * S)))).toEqual([[10 * S, 40 * S]])           // a 30 s cue moves whole
    expect(spans(ok(dragCue(long, 'q1', 'end', -40 * S)))).toEqual([[0, 200_000]])              // the 0.2 s minimum clamps
  })
  it('merging into a caption over 20 s (here 2 min) is allowed', () => {
    const doc = withCues([0, 90 * S, 'one'], [90 * S, 120 * S, 'two'])
    expect(cap(ok(mergeWithNext(doc, 'q1'))).cues).toEqual([{ id: 'q1', start_us: 0, end_us: 120 * S, text: 'one\ntwo' }])
  })
  it('imported cues over 20 s are kept exactly (replace and add at an offset); a 0.19 s or past-4 h one is refused', () => {
    const inc = [{ start_us: 0, end_us: 20_100_000, text: 'a' }, { start_us: 20_100_000, end_us: 50_100_000, text: 'b' },
      { start_us: 50_100_000, end_us: 3_650_100_000, text: 'c' }]
    expect(spans(ok(replaceCues(withCues([0, S, 'x']), 't_c1', inc)))).toEqual(inc.map((c) => [c.start_us, c.end_us]))
    expect(spans(ok(addCuesAtOffset(withCues(), 't_c1', inc, 10 * S)))).toEqual(inc.map((c) => [c.start_us + 10 * S, c.end_us + 10 * S]))
    expect(err(replaceCues(withCues(), 't_c1', [{ start_us: 0, end_us: 190_000, text: 'a' }]))).toMatch(/0\.2 s/)
    expect(err(replaceCues(withCues(), 't_c1', [{ start_us: 0, end_us: MAX_DURATION_US + 1, text: 'a' }]))).toMatch(/4 hours/)
  })
  it('a long caption is only warned about (1–7 s and 17 cps are guidance, not limits)', () => {
    expect(captionWarnings('Long caption', 0, 30 * S, {}, 'en', null)).toEqual([{ code: 'long', message: '30.0 s on screen (at most 7 s)' }])
    expect(captionWarnings('Long caption', 0, 2 * H, {}, 'en', null).map((w) => w.code)).toEqual(['long'])
  })
})

describe('overlay geometry follows the ASS file', () => {
  it('ASS_TO_CSS equals the measured ratios in assets/fonts/fonts.json', () => {
    expect(Object.fromEntries(fontsJson.families.map((f) => [f.family, f.ass_to_css]))).toEqual(ASS_TO_CSS)
  })
  it('scales every length by frame height / sequence height', () => {
    const g = overlayGeometry({ ...DEFAULT_STYLE, size: 54, margin_v: 60, outline_px: 3 }, 540, 1920, 1080)
    expect(g.scale).toBe(0.5)
    expect(g.fontPx).toBeCloseTo(54 * ASS_TO_CSS.Inter * 0.5, 9)
    expect(g.lineHeightPx).toBe(27)
    expect(g.sidePx).toBe(Math.round(1920 * SIDE_MARGIN) * 0.5)
    expect([g.marginPx, g.strokePx, g.padPx]).toEqual([30, 1.5, 0])
    const box = overlayGeometry({ ...DEFAULT_STYLE, box: true, outline_px: 1 }, 1080, 1920, 1080)
    expect([box.strokePx, box.padPx]).toEqual([0, 2])
  })
  it('font runs are sized by their own family ratio, like the ASS writer fn runs', () => {
    const cov: FontCoverage = { 'Inter': [[32, 32], [72, 72], [105, 105]], 'Noto Sans SC': [[0x4e2d, 0x4e2d], [0x6587, 0x6587]] }
    const st = { ...DEFAULT_STYLE, size: 100 }
    const runs = overlayRuns('Hi 中文ア', st, cov, overlayGeometry(st, 540, 1920, 1080))
    expect(runs.map((r) => [r.text, r.fontSize])).toEqual([['Hi ', `${50 * ASS_TO_CSS.Inter}px`], ['中文', `${50 * ASS_TO_CSS['Noto Sans SC']}px`], ['ア', `${50 * ASS_TO_CSS.Inter}px`]])
    expect(runs[1]!.fontFamily).toBe('"AIKinz Caption Noto Sans SC"')
  })
  it('CSS: own face names with the Noto Sans SC fallback, no wrapping, position', () => {
    expect(faceName('Inter')).toBe('AIKinz Caption Inter')
    expect(captionFontFamily('Inter')).toBe('"AIKinz Caption Inter", "AIKinz Caption Noto Sans SC"')
    expect(captionFontFamily('Noto Sans SC')).toBe('"AIKinz Caption Noto Sans SC"')
    const st = { ...DEFAULT_STYLE, position: 'top' as const, box: true, box_color: '#102030', box_opacity: 0.5 }
    const { block, text } = overlayStyles(st, overlayGeometry(st, 1080, 1920, 1080))
    expect(block.top).toBe(60)
    expect(text.whiteSpace).toBe('pre')
    expect(text.background).toBe('rgba(16, 32, 48, 0.5)')
    const mid = overlayStyles({ ...DEFAULT_STYLE, position: 'middle' }, overlayGeometry(DEFAULT_STYLE, 1080, 1920, 1080)).block
    expect(mid.top).toBe('50%')
  })
})

describe('import dialog focus', () => {
  it('starts on the chosen option, so Space cannot switch to Replace by accident', () => {
    const editor = readFileSync(join(ROOT, 'frontend/src/features/video/CaptionEditor.tsx'), 'utf-8')
    expect(editor).toContain('initial="input[name=cap-mode]:checked"')
    const dialog = readFileSync(join(ROOT, 'frontend/src/components/Dialog.tsx'), 'utf-8')
    expect(dialog).toContain('useFocusTrap(ref, onEscape, initial)')
  })
})
