// Caption text rules (PHASE3_M6_PLAN.md §3.1, §4.2). Mirrors
// studio_api/video/graphemes.py, captions.reading_warnings and fonts.runs;
// tests/fixtures/captions/{grapheme_corpus,warnings}.json keep the two equal.
//
// A "character" is one extended grapheme cluster (Intl.Segmenter). Each
// cluster counts 1 whatever its width; line breaks are not counted.

const segmenter = new Intl.Segmenter(undefined, { granularity: 'grapheme' })

export function clusters(text: string): string[] {
  return Array.from(segmenter.segment(text), (s) => s.segment)
}

const isBreak = (c: string) => c === '\n' || c === '\r\n' || c === '\r'

export function graphemeCount(text: string): number {
  let n = 0
  for (const s of segmenter.segment(text)) if (!isBreak(s.segment)) n++
  return n
}

export const lineCounts = (text: string) => text.split('\n').map(graphemeCount)

/** UTF-16 offsets where a cluster starts or ends (0 … text.length): the only
 *  places text may be split. */
export function splitPoints(text: string): number[] {
  const out = [0]
  for (const s of segmenter.segment(text)) out.push(s.index + s.segment.length)
  return out
}

/** The split point nearest to `offset` (a caret position), never inside a cluster. */
export function nearestSplit(text: string, offset: number): number {
  let best = 0
  for (const p of splitPoints(text)) if (Math.abs(p - offset) < Math.abs(best - offset)) best = p
  return best
}

// ── fonts: coverage, fallback runs, regional forms ────────────────────────

export const FALLBACK_FONT = 'Noto Sans SC'
export const REGIONAL_LANGS = ['ja', 'ko', 'zh-TW', 'zh-HK', 'zh-Hant']
export const REGIONAL_WARNING = 'Regional glyph forms: only the Simplified Chinese font is bundled'
const NEUTRAL = new Set([0x0a, 0x0d, 0x20, 0x200b, 0x200c, 0x200d, 0x2060, 0xfe0e, 0xfe0f])

/** Covered code points per family, as sorted [lo, hi] ranges (GET /api/v2/video/fonts). */
export type FontCoverage = Record<string, [number, number][]>

export function covers(ranges: [number, number][], cp: number): boolean {
  let lo = 0, hi = ranges.length - 1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    const r = ranges[mid]!
    if (cp < r[0]) hi = mid - 1
    else if (cp > r[1]) lo = mid + 1
    else return true
  }
  return false
}

function clusterFont(c: string, family: string, cov: FontCoverage): string | null {
  const pts = Array.from(c, (ch) => ch.codePointAt(0)!).filter((p) => !NEUTRAL.has(p))
  if (!pts.length) return family
  for (const fam of [family, FALLBACK_FONT]) {
    const r = cov[fam]
    if (r && pts.every((p) => covers(r, p))) return fam
  }
  return null
}

/** [text, font] runs: the style font, the fallback, or null (not covered). */
export function fontRuns(text: string, family: string, cov: FontCoverage | null): [string, string | null][] {
  const out: [string, string | null][] = []
  for (const c of clusters(text)) {
    const f = cov ? clusterFont(c, family, cov) : family
    const last = out[out.length - 1]
    if (last && last[1] === f) last[0] += c
    else out.push([c, f])
  }
  return out
}

export function uncovered(text: string, family: string, cov: FontCoverage | null): string[] {
  const seen: string[] = []
  for (const [t, f] of fontRuns(text, family, cov)) if (f === null) for (const c of clusters(t)) if (!seen.includes(c)) seen.push(c)
  return seen
}

export const isRegionalLang = (lang: string) => REGIONAL_LANGS.includes(lang) || lang.startsWith('ja-') || lang.startsWith('ko-')

const isRegionalScript = (cp: number) => (cp >= 0x3040 && cp <= 0x30ff) || (cp >= 0x31f0 && cp <= 0x31ff)
  || (cp >= 0x1100 && cp <= 0x11ff) || (cp >= 0x3130 && cp <= 0x318f) || (cp >= 0xac00 && cp <= 0xd7af)

// ── reading rules ──────────────────────────────────────────────────────────

export const RULES = { maxLines: 2, minUs: 1_000_000, maxUs: 7_000_000, maxCps: 17 }
export interface CaptionWarning { code: 'lines' | 'chars' | 'short' | 'long' | 'cps' | 'regional' | 'boxes'; message: string }

const tenths = (us: number) => { const t = Math.floor((us + 50_000) / 100_000); return `${Math.floor(t / 10)}.${t % 10}` }

/** Reading-rule and font warnings for one cue (never changes the cue). */
export function captionWarnings(text: string, startUs: number, endUs: number,
  style: { font?: string | number | boolean; max_chars_per_line?: string | number | boolean }, language: string,
  cov: FontCoverage | null): CaptionWarning[] {
  const out: CaptionWarning[] = []
  const lines = text.split('\n')
  if (lines.length > RULES.maxLines) out.push({ code: 'lines', message: `${lines.length} lines (at most ${RULES.maxLines} are easy to read)` })
  const limit = Number(style.max_chars_per_line ?? 42)
  lines.forEach((line, i) => {
    const n = graphemeCount(line)
    if (n > limit) out.push({ code: 'chars', message: `line ${i + 1}: ${n} characters (at most ${limit})` })
  })
  const dur = endUs - startUs
  if (dur < RULES.minUs) out.push({ code: 'short', message: `${tenths(dur)} s on screen (at least 1 s)` })
  else if (dur > RULES.maxUs) out.push({ code: 'long', message: `${tenths(dur)} s on screen (at most 7 s)` })
  const n = graphemeCount(text)
  if (dur > 0 && n * 1_000_000 > RULES.maxCps * dur) {
    const cps = Math.floor((2 * n * 1_000_000 + dur) / (2 * dur))
    out.push({ code: 'cps', message: `${cps} characters per second (at most ${RULES.maxCps})` })
  }
  if (Array.from(text).some((ch) => isRegionalScript(ch.codePointAt(0)!)) && !isRegionalLang(language)) {
    out.push({ code: 'regional', message: REGIONAL_WARNING })
  }
  const missing = uncovered(text, String(style.font ?? 'Inter'), cov)
  if (missing.length) out.push({ code: 'boxes', message: `shown as boxes or as a system font: ${missing.slice(0, 12).join(' ')}` })
  return out
}

/** Characters per second, rounded half up (for the cue list). */
export function cps(text: string, startUs: number, endUs: number): number {
  const dur = endUs - startUs
  return dur > 0 ? Math.floor((2 * graphemeCount(text) * 1_000_000 + dur) / (2 * dur)) : 0
}
