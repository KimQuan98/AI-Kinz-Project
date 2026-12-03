// The bundled caption fonts in the browser (PHASE3_M6_PLAN.md §4.3).
//
// GET /api/v2/video/fonts gives the manifest; one @font-face per file is made
// from it, pointing at /studio-assets/fonts/<file>, the same files libass
// gets as `fontsdir` in M7. Faces get their own names ("AIKinz Caption …"),
// so the app's UI font can never stand in for a caption font.
//
// Loading is on demand (S2 UX follow-up). Declaring an @font-face downloads
// nothing; a face is fetched only when a caller asks for it with
// useCaptionFaces(): the families and weights of the captions being shown
// (and Noto Sans SC only when some text needs the fallback). Each face is
// fetched once per page. A face that fails is reported; the preview then
// says it is not accurate.
import { useEffect, useState } from 'react'
import { api } from '../../services/api'
import type { CaptionTrack, FontManifest } from '../../types/video'
import { styleOf } from './captionCommands'
import { FALLBACK_FONT, type FontCoverage, fontRuns } from './captionRules'

export const faceName = (family: string) => `AIKinz Caption ${family}`

/** CSS font-family for a caption style font: the font, then the Noto Sans SC
 *  fallback (the same chain as the ASS writer's \fn runs). */
export const captionFontFamily = (family: string) =>
  family === FALLBACK_FONT ? `"${faceName(family)}"` : `"${faceName(family)}", "${faceName(FALLBACK_FONT)}"`

export interface CaptionFontState {
  /** The manifest: loading, ready, unavailable (the server reports no fonts) or failed (it could not be read). */
  status: 'loading' | 'ready' | 'unavailable' | 'failed'
  reason: string | null
  manifest: FontManifest | null
  coverage: FontCoverage | null
}

/** One face: a family at regular (400) or bold (700) weight. */
export interface FaceNeed { family: string; bold: boolean }
export type FaceStatus = 'loading' | 'ready' | 'failed'
export const faceKey = (n: FaceNeed) => `${n.family}|${n.bold ? 700 : 400}`

let shared: Promise<CaptionFontState> | null = null
const faces = new Map<string, Promise<FaceStatus>>()
const faceDone = new Map<string, FaceStatus>()

async function loadManifest(): Promise<CaptionFontState> {
  let manifest: FontManifest
  try {
    manifest = await api.captionFonts()
  } catch (e) {
    return { status: 'failed', reason: e instanceof Error ? e.message : String(e), manifest: null, coverage: null }
  }
  if (!manifest.available) return { status: 'unavailable', reason: manifest.reason, manifest, coverage: null }
  const coverage: FontCoverage = Object.fromEntries(manifest.families.map((f) => [f.family, f.ranges]))
  if (!document.getElementById('aikinz-caption-fonts')) {
    const css = manifest.files.map((f) => `@font-face { font-family: "${faceName(f.family)}"; src: url("/studio-assets/fonts/${encodeURIComponent(f.file)}") format("${f.file.endsWith('.otf') ? 'opentype' : 'truetype'}"); font-weight: ${f.bold ? 700 : 400}; font-style: normal; font-display: block; }`).join('\n')
    const el = document.createElement('style')
    el.id = 'aikinz-caption-fonts'
    el.textContent = css
    document.head.appendChild(el)
  }
  return { status: 'ready', reason: null, manifest, coverage }
}

/** Fetch one face (once per page). `failed` if the manifest has no such file or the browser could not load it. */
export function loadFace(manifest: FontManifest, need: FaceNeed): Promise<FaceStatus> {
  const key = faceKey(need)
  let p = faces.get(key)
  if (!p) {
    const file = manifest.files.find((f) => f.family === need.family && f.bold === need.bold)
    p = !file ? Promise.resolve<FaceStatus>('failed') : document.fonts.load(`${need.bold ? 700 : 400} 32px "${faceName(need.family)}"`, 'Hg中')
      .then((fs): FaceStatus => (fs.length ? 'ready' : 'failed'), (): FaceStatus => 'failed')
    p = p.then((s) => { faceDone.set(key, s); return s })
    faces.set(key, p)
  }
  return p
}

/** Faces already asked for on this page and how they ended (for tests and the status line). */
export const loadedFaces = (): Record<string, FaceStatus> => Object.fromEntries(faceDone)

/** The caption font manifest (coverage, families), fetched once per page. Fetches no font file. */
export function useCaptionFonts(): CaptionFontState {
  const [st, setSt] = useState<CaptionFontState>({ status: 'loading', reason: null, manifest: null, coverage: null })
  useEffect(() => {
    let live = true
    shared ??= loadManifest()
    void shared.then((s) => { if (live) setSt(s) })
    return () => { live = false }
  }, [])
  return st
}

export interface FacesState {
  /** loading: a needed face is still being fetched; ready: every needed face loaded; failed: one did not. */
  status: 'idle' | 'loading' | 'ready' | 'failed'
  failed: string[]                       // "Family (Bold)" of the faces that did not load
}

/** Load the given faces (deduplicated) and report when all are ready. */
export function useCaptionFaces(fonts: CaptionFontState, needs: FaceNeed[]): FacesState {
  const sig = [...new Set(needs.map(faceKey))].sort().join(',')
  const [st, setSt] = useState<{ sig: string; state: FacesState }>({ sig: '', state: { status: 'idle', failed: [] } })
  useEffect(() => {
    const manifest = fonts.manifest
    if (fonts.status !== 'ready' || !manifest || !sig) return
    let live = true
    const list = sig.split(',').map((k) => { const [family, w] = k.split('|'); return { family: family!, bold: w === '700' } })
    void Promise.all(list.map((n) => loadFace(manifest, n).then((s) => [n, s] as const))).then((res) => {
      if (!live) return
      const failed = res.filter(([, s]) => s === 'failed').map(([n]) => `${n.family}${n.bold ? ' (Bold)' : ''}`)
      setSt({ sig, state: { status: failed.length ? 'failed' : 'ready', failed } })
    })
    return () => { live = false }
  }, [fonts.status, fonts.manifest, sig])
  if (fonts.status !== 'ready' || !sig) return { status: 'idle', failed: [] }
  return st.sig === sig ? st.state : { status: 'loading', failed: [] }
}

/** The faces needed to draw these captions: each run's family at the style's weight. */
export function facesFor(shown: { track: CaptionTrack; text: string }[], cov: CaptionFontState['coverage']): FaceNeed[] {
  const out: FaceNeed[] = []
  for (const { track, text } of shown) {
    const st = styleOf(track)
    for (const [, fam] of fontRuns(text, st.font, cov)) out.push({ family: fam ?? st.font, bold: st.bold })
  }
  return out
}
