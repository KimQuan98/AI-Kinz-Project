// M6 S2 UX follow-up (owner request): the caption language menu and its
// language-tag rule, the 12 bundled caption fonts and their on-demand loading,
// and the caption resize handles' source contract. Browser behaviour (dragging
// at low zoom, saving, axe) is checked in tests/e2e/phase3_m6_flow.py and
// phase3_m6_keyboard_a11y.py.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CaptionTrack, FontManifest, Timeline } from '../../types/video'
import { CAPTION_FONTS, DEFAULT_STYLE, FONT_CHOICES, FONT_GROUPS, addCaptionTrack, captionTracks, setCaptionLanguage, styleOf } from './captionCommands'
import { faceKey, facesFor, loadFace } from './captionFonts'
import {
  LANGUAGES, OTHER, REGIONAL_LANGS, canonicalLanguage, isRegionalLang, languageChoice, languageLabel, validLanguage,
} from './captionLanguages'
import type { FontCoverage } from './captionRules'
import { ASS_TO_CSS } from './overlayGeometry'
import { CUE_FLOOR_PX, CUE_MIN_PX, layoutCues } from './virtual'

const HERE = fileURLToPath(new URL('.', import.meta.url))
const ROOT = fileURLToPath(new URL('../../../../', import.meta.url))
const read = (p: string) => JSON.parse(readFileSync(join(ROOT, p), 'utf-8'))
const fontsJson = read('assets/fonts/fonts.json') as {
  families: { family: string; group: string; ass_to_css: number; libass_cap_px_at_200: number; cap_height_em: number }[]
  files: { file: string; family: string; bold: boolean; size: number }[]
}
const base = read('tests/fixtures/timeline/commands/base.json') as { timeline: Timeline }
const src = (f: string) => readFileSync(join(HERE, f), 'utf-8')

function withCaptions(): { doc: Timeline; track: CaptionTrack } {
  const r = addCaptionTrack(base.timeline)
  if (!r.ok) throw new Error(r.error)
  return { doc: r.doc, track: captionTracks(r.doc).at(-1)! }
}

describe('caption language menu', () => {
  it('lists the requested languages by name, each with its code', () => {
    const want: Record<string, string> = {
      English: 'en', 'Bahasa Melayu': 'ms', 'Chinese (Simplified)': 'zh-Hans', 'Chinese (Traditional)': 'zh-Hant', Tamil: 'ta',
      Indonesian: 'id', Japanese: 'ja', Korean: 'ko', Thai: 'th', Vietnamese: 'vi', Cantonese: 'yue', Spanish: 'es',
      French: 'fr', German: 'de', 'Portuguese (Brazil)': 'pt-BR', Arabic: 'ar', Hindi: 'hi',
    }
    expect(Object.fromEntries(LANGUAGES.map((l) => [l.label, l.code]))).toEqual(want)
    expect(LANGUAGES[0]!.code).toBe('en')
    for (const l of LANGUAGES) expect(validLanguage(l.code)).toBe(true)
  })

  it('"Other…" is always the last option, and the help text says what the field is for', () => {
    const ed = src('CaptionEditor.tsx')
    expect(ed).toMatch(/\{LANGUAGES\.map\(\(l\) => <option key=\{l\.code\} value=\{l\.code\}>\{l\.label\}<\/option>\)\}\s*<option value=\{OTHER\}>Other…<\/option>\s*<\/select>/)
    // S4 owner UI follow-up: the same texts, now in the fields' information icons (FieldRow help)
    expect(ed).toContain('<FieldRow label="Enter language code"')
    expect(ed).toContain('placeholder="e.g. fil, sw, pt-PT"')
    expect(ed).toContain("LANGUAGE_CODE_HELP = 'Enter a standard language code for another language.'")
    expect(ed.replace(/\s+/g, ' ')).toContain('Identifies the language used in this subtitle track. Helps AI Kinz check font and regional character support. It does not translate the text.')
    expect(ed).toMatch(/<select id=\{`\$\{ids\}-lang`\} className="select sm" value=\{choice\} disabled=\{track\.locked\}/)
    expect(ed).toMatch(/<input id=\{`\$\{ids\}-code`\} className="input sm" value=\{custom\} disabled=\{track\.locked\}/)
  })

  it('a stored code shows as its menu entry; anything else shows as Other with the code kept', () => {
    expect(languageChoice('en')).toBe('en')
    expect(languageChoice('pt-BR')).toBe('pt-BR')
    expect(languageChoice('zh-hant')).toBe('zh-Hant')            // case-insensitive
    for (const old of ['zh', 'zh-TW', 'fil', 'en-GB', 'pt-PT']) expect(languageChoice(old)).toBe(OTHER)
    expect(languageLabel('yue')).toBe('Cantonese')
    expect(languageLabel('fil')).toBe('fil')
  })

  it('accepts the supported BCP 47 subset (language[-Script][-REGION][-variant]{0,2}) and every value the S2 rule accepted; rejects anything else', () => {
    for (const ok of ['fil', 'sw', 'pt-PT', 'zh-Hant-HK', 'sr-Latn-RS', 'es-419', 'de-CH-1996', 'ZH-HANT', 'en-abc', 'zh', 'yue-HK'])
      expect(validLanguage(ok), ok).toBe(true)
    for (const bad of ['', 'e', 'english', 'en_US', 'en-', '-en', 'zh-Hant-HK-x', '1en', 'en US', 'zh-Hans-Hant', 'en-<b>', 'a'.repeat(40)])
      expect(validLanguage(bad), bad).toBe(false)
    // Outside the supported subset: extensions, private use and irregular tags.
    for (const bad of ['en-u-ca-gregory', 'x-klingon', 'en-x-private', 'i-klingon', 'de-DE-u-co-phonebk'])
      expect(validLanguage(bad), bad).toBe(false)
  })

  it('underscores: the stored value never has one, but a typed en_US is accepted as en-US', () => {
    // validLanguage checks a stored value, so it refuses "en_US"; the typed field and
    // setCaptionLanguage first normalise "_" to "-" (canonicalLanguage), then validate.
    expect(validLanguage('en_US')).toBe(false)
    expect(canonicalLanguage('en_US')).toBe('en-US')
    expect(validLanguage(canonicalLanguage('en_US'))).toBe(true)
    const { doc, track } = withCaptions()
    const r = setCaptionLanguage(doc, track.id, 'en_US')
    expect(r.ok && captionTracks(r.doc).at(-1)!.language).toBe('en-US')
    expect(src('CaptionEditor.tsx')).toContain('const code = canonicalLanguage(draft)')
  })

  it('a typed code gets conventional casing', () => {
    expect(canonicalLanguage(' ZH-hant-hk ')).toBe('zh-Hant-HK')
    expect(canonicalLanguage('PT-pt')).toBe('pt-PT')
    expect(canonicalLanguage('sr_latn_rs')).toBe('sr-Latn-RS')
    expect(canonicalLanguage('FIL')).toBe('fil')
    expect(canonicalLanguage('es-419')).toBe('es-419')
  })

  it('setCaptionLanguage stores the canonical code, refuses invalid codes and locked tracks', () => {
    const { doc, track } = withCaptions()
    const r = setCaptionLanguage(doc, track.id, 'zh-hant')
    expect(r.ok && captionTracks(r.doc).at(-1)!.language).toBe('zh-Hant')
    const bad = setCaptionLanguage(doc, track.id, 'english')
    expect(bad.ok).toBe(false)
    const locked = structuredClone(doc)
    captionTracks(locked).at(-1)!.locked = true
    expect(setCaptionLanguage(locked, track.id, 'fr').ok).toBe(false)
  })

  it('regional forms: Japanese, Korean, Traditional Chinese (any region) and Cantonese', () => {
    for (const l of ['ja', 'ko', 'zh-Hant', 'zh-TW', 'zh-HK', 'zh-MO', 'zh-Hant-HK', 'yue', 'yue-HK', 'JA', 'ko-KR']) expect(isRegionalLang(l), l).toBe(true)
    for (const l of ['zh-Hans', 'zh', 'zh-CN', 'yue-Hans', 'en', 'ms', 'ta', 'vi']) expect(isRegionalLang(l), l).toBe(false)
    expect(REGIONAL_LANGS).toEqual(['ja', 'ko', 'zh-TW', 'zh-HK', 'zh-MO', 'zh-Hant', 'yue'])
    const ed = src('CaptionEditor.tsx').replace(/\s+/g, ' ')
    expect(ed).toContain('the bundled Chinese font, Noto Sans SC, is Simplified Chinese')
  })
})

describe('the 12 bundled caption fonts', () => {
  it('menu order, groups and the default (Inter) match the manifest and the server allow-list', () => {
    expect([...CAPTION_FONTS]).toEqual(fontsJson.families.map((f) => f.family))
    expect(FONT_CHOICES.map((f) => f.value)).toEqual([...CAPTION_FONTS])
    expect(Object.fromEntries(FONT_CHOICES.map((f) => [f.value, f.group]))).toEqual(Object.fromEntries(fontsJson.families.map((f) => [f.family, f.group])))
    expect(FONT_GROUPS).toEqual(['Sans-serif', 'Condensed / display', 'Serif', 'CJK'])
    expect(DEFAULT_STYLE.font).toBe('Inter')
    const timeline = readFileSync(join(ROOT, 'studio_api/video/timeline.py'), 'utf-8')
    const allow = /FONTS = \(([^)]*)\)/.exec(timeline)![1]!.match(/"[^"]+"/g)!.map((x) => x.slice(1, -1))
    expect(allow).toEqual([...CAPTION_FONTS])
  })

  it('each family has a Regular and a Bold file and its own measured ratio', () => {
    for (const f of CAPTION_FONTS) {
      expect(fontsJson.files.filter((x) => x.family === f).map((x) => x.bold).sort()).toEqual([false, true])
      expect(ASS_TO_CSS[f]).toBe(fontsJson.families.find((x) => x.family === f)!.ass_to_css)
    }
    expect(new Set(Object.values(ASS_TO_CSS)).size).toBe(12)
  })

  it('an existing track keeps its saved font; a track without one gets Inter', () => {
    const { track } = withCaptions()
    expect(styleOf({ ...track, style: { font: 'Noto Sans' } }).font).toBe('Noto Sans')
    expect(styleOf({ ...track, style: {} }).font).toBe('Inter')
  })

  it('the style menu groups the fonts and shows a sample in the chosen face', () => {
    const st = src('CaptionStyle.tsx')
    expect(st).toContain('<optgroup key={g} label={g}>')
    expect(st).toContain('data-testid="font-sample"')
    expect(st).toContain('useCaptionFaces(fonts, [{ family: st.font, bold: st.bold }])')
  })
})

describe('caption fonts load on demand', () => {
  const manifest = { available: true, reason: null, fallback: 'Noto Sans SC', families: [],
    files: fontsJson.files.map((f) => ({ ...f, weight: f.bold ? 700 : 400, version: '', sha256: '' })) } as unknown as FontManifest
  afterEach(() => { vi.unstubAllGlobals() })

  it('loads only the faces asked for, each once', async () => {
    const load = vi.fn(async (spec: string) => [spec])
    vi.stubGlobal('document', { fonts: { load } })
    expect(await loadFace(manifest, { family: 'Roboto', bold: false })).toBe('ready')
    expect(await loadFace(manifest, { family: 'Roboto', bold: false })).toBe('ready')
    expect(await loadFace(manifest, { family: 'Roboto', bold: true })).toBe('ready')
    expect(load.mock.calls.map((c) => c[0])).toEqual(['400 32px "AIKinz Caption Roboto"', '700 32px "AIKinz Caption Roboto"'])
  })

  it('a face the browser cannot load, or one not in the manifest, is reported as failed', async () => {
    vi.stubGlobal('document', { fonts: { load: vi.fn(async () => { throw new Error('network') }) } })
    expect(await loadFace(manifest, { family: 'Oswald', bold: true })).toBe('failed')
    expect(await loadFace(manifest, { family: 'Comic Sans', bold: false })).toBe('failed')
  })

  it('the overlay needs the style font, and Noto Sans SC only when the text falls back to it', () => {
    const cov: FontCoverage = { 'Playfair Display': [[0x20, 0x7e]], 'Noto Sans SC': [[0x20, 0x7e], [0x4e00, 0x9fff]] }
    const { track } = withCaptions()
    const t = { ...track, style: { ...DEFAULT_STYLE, font: 'Playfair Display' as const, bold: true } }
    expect(facesFor([{ track: t, text: 'Hello' }], cov).map(faceKey)).toEqual(['Playfair Display|700'])
    expect([...new Set(facesFor([{ track: t, text: 'Hi 你好' }], cov).map(faceKey))]).toEqual(['Playfair Display|700', 'Noto Sans SC|700'])
  })

  it('the manifest fetch declares @font-face rules but loads no font file; the preview waits for its faces', () => {
    const cf = src('captionFonts.ts')
    const manifestFn = cf.slice(cf.indexOf('async function loadManifest'), cf.indexOf('export function loadFace'))
    expect(manifestFn).not.toContain('document.fonts.load')
    expect(src('CaptionOverlay.tsx')).toContain('useCaptionFaces(fonts, facesFor(shown, fonts.coverage))')
    expect(src('CaptionOverlay.tsx')).toContain('the preview uses a fallback and is not accurate')
  })
})

describe('caption resize handles (source contract)', () => {
  const tl = src('TimelinePanel.tsx')
  it('each editable cue has a start and an end handle: sliders with names, values and arrow keys', () => {
    expect(tl).toContain("{editable && (['start', 'end'] as const).map((edge) => {")
    expect(tl).toContain('role="slider"')
    expect(tl).toContain("aria-label={`${edge === 'start' ? 'Start' : 'End'} of caption “${short}”`}")
    expect(tl).toContain('onKeyDown={(e) => onCueHandleKey(e, c.id, edge)}')
    expect(tl).toContain('const editable = !t.locked && !readOnly')
  })
  it('the body always moves; no edge zones inside the body any more', () => {
    expect(tl).not.toContain('rect.width > 3 * EDGE_PX')
    expect(tl).toContain('cueDrag.current = { id, mode: edge, x0: e.clientX, base: doc, moved: false, result: null }')
  })
  it('narrow cues show the handles as tabs below the body, never beside it over a neighbour (S2 UX review)', () => {
    const css = readFileSync(join(HERE, '../../styles/video-studio.css'), 'utf-8')
    expect(css).toContain('.tl-cue-wrap.narrow .cue-handle { top: 100%; bottom: auto; height: 9px; }')
    expect(css).toContain('.tl-cue-wrap.narrow .cue-handle.l { left: auto; right: 50%;')
    expect(css).toContain('.tl-cue-wrap.narrow .cue-handle.r { right: auto; left: 50%;')
    expect(css).not.toContain('right: 100%')
    expect(css).not.toContain('left: 100%')
    expect(css).toMatch(/\.tl-cue-wrap \{ position: absolute; top: 9px; bottom: 9px; \}/)   // the tabs fit the 9 px strip
    expect(css).toMatch(/\.cue-handle \{[^}]*cursor: ew-resize;/)
    expect(tl).toContain('style={{ left: b.left, width: b.width }}>')                    // the box from layoutCues
  })
  it('cues are drawn on whole pixels; the 4 px floor only widens a cue into free space', () => {
    const S = 1e6, pps = 2                                                  // 2 px per second
    const at = (cues: { id: string; start_us: number; end_us: number }[], p = pps) =>
      Object.fromEntries(layoutCues(cues, p).map((b) => [b.cues.map((c) => c.id).join('+'), { left: b.left, width: b.width }]))
    const q = (id: string, a: number, b: number) => ({ id, start_us: Math.round(a * S), end_us: Math.round(b * S) })
    expect(at([q('a', 0, 1)]).a).toEqual({ left: 0, width: 4 })                              // alone: floored
    expect(at([q('a', 0, 1), q('b', 1, 2)]).a).toEqual({ left: 0, width: 2 })               // touching: true width
    expect(at([q('a', 0, 1), q('b', 1.5, 2.5)]).a).toEqual({ left: 0, width: 3 })           // a 1 px gap: up to the neighbour
    expect(at([q('a', 0, 10), q('b', 10, 11)]).a).toEqual({ left: 0, width: 20 })           // wide: true width
    // fractional px (12.58 px/s): touching cues share one whole-pixel edge, each within 0.5 px of its true time
    const p = 12.5828125, l1 = at([q('a', 60, 61), q('b', 61, 62)], p), a = l1.a!, b = l1.b!
    expect(a.left + a.width).toBe(b.left)
    for (const [x, us] of [[a.left, 60 * S], [b.left, 61 * S], [b.left + b.width, 62 * S]] as const) expect(Math.abs(x - (us / S) * p)).toBeLessThanOrEqual(0.5)
    const l2 = at([q('d', 70, 70.2), q('e', 70.2, 70.4), q('f', 70.4, 70.6)], p), d = l2.d!, e = l2.e!
    expect(d.left + d.width).toBe(e.left)                                   // 0.2 s cues (~2.5 px) touching, each on its own
    expect(Number.isInteger(d.left) && Number.isInteger(d.width) && Number.isInteger(e.width)).toBe(true)
    // unsorted input is laid out in time order
    expect(layoutCues([q('c', 2, 3), q('a', 0, 1), q('b', 1, 2), q('d', 5, 6)], 20).map((x) => x.cues[0]!.id)).toEqual(['a', 'b', 'c', 'd'])
  })
})

describe('captions at low zoom (S2 UX review 2): never 0 px, never overlapping, every caption drawn once', () => {
  const S = 1e6
  type Q = { id: string; start_us: number; end_us: number }
  const q = (id: string, a: number, b: number): Q => ({ id, start_us: Math.round(a * S), end_us: Math.round(b * S) })
  const trio = (pre: string, t0: number, dur: number) => [1, 2, 3].map((i) => q(`${pre}${i}`, t0 + dur * (i - 1), t0 + dur * i))
  /** Every rule the lane relies on; returns the problems found (none expected). */
  function problems(cues: Q[], pps: number, pinned: string | null = null): string[] {
    const boxes = layoutCues(cues, pps, pinned)
    const out: string[] = []
    const seen = boxes.flatMap((b) => b.cues.map((c) => c.id))
    if (seen.length !== cues.length || new Set(seen).size !== cues.length) out.push('not every caption exactly once')
    const flow = boxes.filter((b) => b.cues[0]!.id !== pinned)
    flow.forEach((b, i) => {
      const name = b.cues.map((c) => c.id).join('+')
      if (b.width < CUE_MIN_PX) out.push(`${name}: ${b.width} px`)
      if (!Number.isInteger(b.left) || !Number.isInteger(b.width)) out.push(`${name}: fractional`)
      const trueL = (b.cues[0]!.start_us / S) * pps, trueR = Math.round((Math.max(...b.cues.map((c) => c.end_us)) / S) * pps)
      if (Math.abs(b.left - trueL) > CUE_MIN_PX + 0.5) out.push(`${name}: starts ${b.left} px, true ${trueL.toFixed(2)}`)
      if (b.left + b.width < trueR || b.left + b.width > Math.max(trueR, b.left + CUE_FLOOR_PX)) out.push(`${name}: ends ${b.left + b.width}, true ${trueR}`)
      const nx = flow[i + 1]
      if (nx && b.left + b.width > nx.left) out.push(`${name} overlaps the next box`)
      if (b.cues.length > 1 && b.cues.every((c) => Math.round((c.end_us / S) * pps) - Math.round((c.start_us / S) * pps) >= CUE_MIN_PX))
        out.push(`${name}: grouped although each is ${CUE_MIN_PX} px wide`)
    })
    return out
  }

  it('touching 0.2 s and 1 s captions at 0.1, 0.3 and 0.6 px/s: groups, never 0 px', () => {
    const cues = [...trio('z', 100, 0.2), ...trio('o', 200, 1), q('end', 300, 301)]
    for (const pps of [0.1, 0.3, 0.6]) {
      expect(problems(cues, pps), `${pps} px/s`).toEqual([])
      const boxes = layoutCues(cues, pps)
      expect(boxes.every((b) => b.width >= CUE_MIN_PX)).toBe(true)
      // each trio is under 2 px per caption at these zooms, so each becomes one group of three
      expect(boxes.map((b) => b.cues.map((c) => c.id).join('+'))).toEqual(['z1+z2+z3', 'o1+o2+o3', 'end'])
    }
  })

  it('a tiny caption next to a long one borrows at most 2 px instead of grouping the long one', () => {
    const boxes = layoutCues([q('m1', 700, 700.2), q('m2', 700.2, 720.2), q('m3', 760, 780), q('m4', 780, 780.2)], 0.63)
    expect(boxes.map((b) => [b.cues.map((c) => c.id).join('+'), b.left, b.width])).toEqual([
      ['m1', 441, 2], ['m2', 443, 11],                                       // m2 (true 441.1–453.7) starts 2 px later
      ['m3', 479, 12], ['m4', 491, 4]])                                      // m4 has free space after it: the 4 px floor
  })

  it('long sequences at fit zoom: 30 min of imported-style 2 s captions, and 4 h of them', () => {
    const run = (n: number, dur: number, gapEvery = 0) => Array.from({ length: n }, (_, i) => {
      const t = i * dur + (gapEvery && i % gapEvery === 0 ? 0.04 : 0)
      return q(`r${i}`, t, (i + 1) * dur)
    })
    const fit = (seconds: number) => (1192 * 0.95) / seconds                // fitPps for a 1192 px view
    for (const [n, dur] of [[900, 2], [450, 4], [7200, 2]] as const) {
      const cues = run(n, dur, 7), pps = fit(n * dur)
      const t0 = performance.now()
      expect(problems(cues, pps), `${n} × ${dur} s at ${pps.toFixed(3)} px/s`).toEqual([])
      expect(performance.now() - t0).toBeLessThan(500)
    }
  })

  it('random tracks at random zooms keep every rule (seeded)', () => {
    let seed = 7
    const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2 ** 31) / 2 ** 31)
    const frame = 1e6 / 30
    for (let trial = 0; trial < 400; trial++) {
      const cues: Q[] = []
      let t = Math.floor(rnd() * 90) * frame
      const n = 1 + Math.floor(rnd() * 40)
      for (let i = 0; i < n; i++) {
        const r = rnd(), frames = r < 0.4 ? 6 : r < 0.7 ? 6 + Math.floor(rnd() * 30) : r < 0.9 ? 30 + Math.floor(rnd() * 300) : 600 + Math.floor(rnd() * 3000)
        const dur = Math.round(frames * frame)
        cues.push({ id: `c${i}`, start_us: Math.round(t), end_us: Math.round(t) + dur })
        t += dur + (rnd() < 0.6 ? 0 : Math.floor(rnd() * 60) * frame)
      }
      const pps = 0.02 * Math.pow(2, rnd() * 14)                            // 0.02 … ~330 px/s
      expect(problems(cues, pps), `trial ${trial} at ${pps}`).toEqual([])
      const pinned = cues[Math.floor(rnd() * cues.length)]!.id
      expect(problems(cues, pps, pinned), `trial ${trial} pinned`).toEqual([])
      expect(layoutCues(cues, pps)).toEqual(layoutCues([...cues].reverse(), pps))   // deterministic, order-independent
    }
  })

  it('the caption being dragged is drawn on its own, in time order (its element is never moved), at least 2 px wide', () => {
    const cues = trio('z', 100, 0.2)
    const boxes = layoutCues(cues, 0.3, 'z2')
    expect(boxes.map((b) => b.cues.map((c) => c.id).join('+'))).toEqual(['z1+z3', 'z2'])   // z1 and z3 group; z2 after z1 by start
    const dragged = boxes.find((b) => b.cues[0]!.id === 'z2')!
    expect(dragged.width).toBeGreaterThanOrEqual(CUE_MIN_PX)
    const wide = layoutCues(trio('o', 200, 1), 20, 'o2')                  // at a normal zoom nothing groups: o1, o2, o3 in order
    expect(wide.map((b) => b.cues[0]!.id)).toEqual(['o1', 'o2', 'o3'])
  })

  it('a group is a zoom-in button with a name, never a drag or resize target (source contract)', () => {
    const tl = src('TimelinePanel.tsx'), page = src('../../pages/VideoStudio/VideoStudioPage.tsx')
    expect(tl).toContain("className={`tl-cue-cluster${selIds.length ? ' selected' : ''}`} role=\"button\"")
    expect(tl).toContain("data-cue-cluster={ids.join(' ')}")
    expect(tl).toContain('onClick={(e) => { if (!e.altKey) openGroup(ids, s0, b.endUs, false) }}')
    expect(tl).toContain('openGroup(ids, s0, b.endUs, true)')                                         // Enter / Space
    expect(tl).toContain('?? scrollRef.current?.querySelector<HTMLElement>(`[data-cue-cluster~="${id}"]`)')  // focus lands on the group
    expect(tl).toContain('layoutCues(t.cues, pps, pinnedCue)')
    expect(page).toContain("closest<HTMLElement>('[data-clip], [data-cue], [data-cue-cluster]')")
    const group = tl.slice(tl.indexOf('if (b.cues.length > 1) {'), tl.indexOf('const c = b.cues[0]!'))
    expect(group).not.toContain('cue-handle')
    expect(group).not.toContain('onCueDown')
  })
})
