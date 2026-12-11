import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// M8 S2 (PHASE3_M8_PLAN.md §4 S2, K1, K2, K5): a source scan proving that no
// enabled Studio control offers an item that is not built.
//
// Every occurrence of a PHASE3_PLAN.md §11 term, or of an image feature that
// is not built (capabilities group E), in the frontend source must be in
// REVIEWED with the same count and a reason it is not a control. A new
// occurrence anywhere fails until someone reviews it. The browser scan
// (tests/e2e/m8_s2_scope_scan.py) checks the rendered controls.

const SRC = fileURLToPath(new URL('../', import.meta.url))

const TERMS: Record<string, RegExp> = {
  keyframes: /keyframe/gi,
  motion_tracking: /motion.?track|subject.?track/gi,
  multicam: /multi.?cam/gi,
  colour_wheels_curves_luts: /colou?r.?wheel|\bcurves\b|\bLUTs?\b/gi,
  speed_ramps: /speed.?ramp/gi,
  generative_video: /generative.?video|\bb-?roll\b/gi,
  diarisation: /diari[sz]|speaker.?(label|identif)/gi,
  translation: /translat(?!e[XY]?\()/gi,           // not the CSS translate() function
  gpu_encoding: /nvenc|\bqsv\b|\bamf\b|gpu.?encod|hardware.?encod/gi,
  collaborative_editing: /collaborat|co-?edit/gi,
  sync_lock: /sync.?lock/gi,
  edit_modes: /overwrite|insert.?(and.?push|mode)|edit.?mode/gi,
  persistent_undo: /undo.?history|persistent.?undo/gi,
  quick_preview_compositing: /composit/gi,
  image_not_built: /text.?detection|\bocr\b|text.?removal|object.?removal|inpaint|generative.?fill|background.?generation|bg.?generation/gi,
}

// file (relative to src/) → term → [count, why this is not a control offering it]
const REVIEWED: Record<string, Record<string, [number, string]>> = {
  'features/video/CaptionEditor.tsx': { translation: [1, 'help text: the track language "does not translate the text"'] },
  'features/video/captionLanguages.ts': { translation: [1, 'code comment: does not translate'] },
  'features/video/TranscribePanel.tsx': { translation: [2, 'help text: the transcript "is not a translation"; translating is not available'] },
  'pages/Settings/SettingsPage.tsx': { translation: [1, 'Settings text: the Studio UI is English-only; UI translations are not built'] },
  'features/video/commands.ts': { sync_lock: [1, 'code comment: "there is no sync lock in this version"'] },
  'features/video/history.ts': { persistent_undo: [1, 'code comment about the in-session undo stack'] },
  'features/video/TimelinePanel.tsx': { persistent_undo: [2, 'Undo/Redo tooltips: "Undo history is kept for this session only"'] },
  'features/video/MediaPreview.tsx': { keyframes: [1, 'code comment: the proxy has a video keyframe (GOP) every 0.5 s'] },
  'types/video.ts': { keyframes: [1, 'ProxyInfo.keyframe_s: the proxy GOP interval, not animation'] },
  'features/image/GenerativePanel.tsx': { image_not_built: [5, 'NOT_BUILT ids: listed as "Not built yet" cards without a button'] },
}

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n)
    if (statSync(p).isDirectory()) return sources(p)
    return /\.(ts|tsx)$/.test(n) && !/\.test\.ts$/.test(n) ? [p] : []
  })
}

const read = (rel: string) => readFileSync(join(SRC, rel), 'utf-8')

describe('M8 S2 scope labels: source scan', () => {
  it('every §11 and not-built image term in the source is reviewed, with its count', () => {
    const found: Record<string, Record<string, number>> = {}
    for (const p of sources(SRC)) {
      const rel = relative(SRC, p).replaceAll('\\', '/')
      const text = readFileSync(p, 'utf-8')
      for (const [term, re] of Object.entries(TERMS)) {
        const n = [...text.matchAll(re)].length
        if (n) (found[rel] ??= {})[term] = n
      }
    }
    const want = Object.fromEntries(Object.entries(REVIEWED).map(([f, t]) =>
      [f, Object.fromEntries(Object.entries(t).map(([k, [n]]) => [k, n]))]))
    expect(found).toEqual(want)
  })

  it('the Generator page cannot generate: prompt and Generate are disabled', () => {
    const g = read('pages/Generator/GeneratorPage.tsx')
    expect(g).toMatch(/<textarea id="gen-prompt"[^>]*\bdisabled\b/)
    const generate = g.match(/<Button[^>]*>[^<]*<Sparkles[^>]*\/>\s*Generate[^<]*<\/Button>/)
    expect(generate?.[0]).toMatch(/\bdisabled\b/)
    expect(generate?.[0]).not.toMatch(/onClick/)
    // and no client request path can start generation
    expect(read('services/api.ts')).not.toMatch(/['`"]\/api\/[^'`"]*generat/i)
  })

  it('the not-built image features are cards without a control', () => {
    const p = read('features/image/GenerativePanel.tsx')
    expect(p).toMatch(/const NOT_BUILT = \['text_detection', 'text_removal', 'object_removal', 'generative_fill', 'bg_generation'\]/)
    const tail = p.slice(p.indexOf('Not built yet'))
    expect(tail.length).toBeGreaterThan(20)
    expect(tail).not.toMatch(/<Button|<button|onClick|<input|<select/)
  })
})
