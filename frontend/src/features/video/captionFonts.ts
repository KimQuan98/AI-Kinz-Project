// The bundled caption fonts in the browser (PHASE3_M6_PLAN.md §4.3).
//
// GET /api/v2/video/fonts gives the manifest; one @font-face per file is made
// from it, pointing at /studio-assets/fonts/<file> — the same files libass
// gets as `fontsdir` in M7. Faces get their own names ("AIKinz Caption …"),
// so the app's UI font can never stand in for a caption font. The overlay
// waits for document.fonts.load() of each face and says so if one fails.
import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { FontManifest } from '../../types/video'
import { FALLBACK_FONT, type FontCoverage } from './captionRules'

export const faceName = (family: string) => `AIKinz Caption ${family}`

/** CSS font-family for a caption style font: the font, then the Noto Sans SC
 *  fallback (the same chain as the ASS writer's \fn runs). */
export const captionFontFamily = (family: string) =>
  family === FALLBACK_FONT ? `"${faceName(family)}"` : `"${faceName(family)}", "${faceName(FALLBACK_FONT)}"`

export interface CaptionFontState {
  status: 'loading' | 'ready' | 'unavailable' | 'failed'
  reason: string | null
  manifest: FontManifest | null
  coverage: FontCoverage | null
  failed: string[]                       // faces that did not load
}

let shared: Promise<CaptionFontState> | null = null

async function load(): Promise<CaptionFontState> {
  let manifest: FontManifest
  try {
    manifest = await api.captionFonts()
  } catch (e) {
    return { status: 'failed', reason: e instanceof Error ? e.message : String(e), manifest: null, coverage: null, failed: [] }
  }
  if (!manifest.available) return { status: 'unavailable', reason: manifest.reason, manifest, coverage: null, failed: [] }
  const coverage: FontCoverage = Object.fromEntries(manifest.families.map((f) => [f.family, f.ranges]))
  if (!document.getElementById('aikinz-caption-fonts')) {
    const css = manifest.files.map((f) => `@font-face { font-family: "${faceName(f.family)}"; src: url("/studio-assets/fonts/${encodeURIComponent(f.file)}") format("${f.file.endsWith('.otf') ? 'opentype' : 'truetype'}"); font-weight: ${f.bold ? 700 : 400}; font-style: normal; font-display: block; }`).join('\n')
    const el = document.createElement('style')
    el.id = 'aikinz-caption-fonts'
    el.textContent = css
    document.head.appendChild(el)
  }
  const failed: string[] = []
  await Promise.all(manifest.files.map(async (f) => {
    const spec = `${f.bold ? 700 : 400} 32px "${faceName(f.family)}"`
    try {
      const faces = await document.fonts.load(spec, 'Hg中')
      if (!faces.length) failed.push(f.file)
    } catch { failed.push(f.file) }
  }))
  return { status: failed.length ? 'failed' : 'ready', reason: failed.length ? `Caption font did not load: ${failed.join(', ')}` : null,
    manifest, coverage, failed }
}

/** The caption fonts, loaded once per page. */
export function useCaptionFonts(): CaptionFontState {
  const [st, setSt] = useState<CaptionFontState>({ status: 'loading', reason: null, manifest: null, coverage: null, failed: [] })
  useEffect(() => {
    let live = true
    shared ??= load()
    void shared.then((s) => { if (live) setSt(s) })
    return () => { live = false }
  }, [])
  return st
}
