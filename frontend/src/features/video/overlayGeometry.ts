// Caption preview over Quick Preview (PHASE3_M6_PLAN.md §4.3). Geometry
// follows the ASS file the writer makes (captions.write_ass): PlayRes = the
// sequence size, so every length scales by frame height / sequence height;
// the font size is converted with the measured ASS_TO_CSS ratio per family;
// line height = the ASS font size (libass: winAscent + winDescent); no
// automatic wrapping (WrapStyle 2: only the cue's own line breaks); side
// margins 5% of the width; the outline is a stroke of outline_px, or a box.
import type { CSSProperties } from 'react'
import type { CaptionTrack, CuePos, Timeline, TrackPos } from '../../types/video'
import { captionTracks, cueAt, resolvedPos, type CaptionStyle } from './captionCommands'
import { captionFontFamily } from './captionFonts'
import { type FontCoverage, fontRuns } from './captionRules'

/** CSS px per ASS font-size unit, measured from libass cap height
 *  (tools/build_font_manifest.py → assets/fonts/fonts.json; vitest keeps them equal). */
export const ASS_TO_CSS: Record<CaptionStyle['font'], number> = {
  'Inter': 0.8247, 'Roboto': 0.7596, 'Open Sans': 0.6934, 'Lato': 0.7048, 'Montserrat': 0.6429, 'Poppins': 0.5659,
  'Nunito Sans': 0.695, 'Noto Sans': 0.6583, 'Oswald': 0.5864, 'Merriweather': 0.6528, 'Playfair Display': 0.8757,
  'Noto Sans SC': 0.6889,
}
export const SIDE_MARGIN = 0.05

function rgba(hex: string, a: number) {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`
}

export interface OverlayGeometry { fontPx: number; lineHeightPx: number; sidePx: number; marginPx: number; strokePx: number; padPx: number; scale: number }

/** Pixel geometry of a caption style drawn in a frame `frameH` px tall for a sequence `seqW`×`seqH`. */
export function overlayGeometry(style: CaptionStyle, frameH: number, seqW: number, seqH: number): OverlayGeometry {
  const scale = frameH / seqH
  return {
    scale,
    fontPx: style.size * ASS_TO_CSS[style.font] * scale,
    lineHeightPx: style.size * scale,
    sidePx: Math.round(seqW * SIDE_MARGIN) * scale,
    marginPx: style.margin_v * scale,
    strokePx: style.box ? 0 : style.outline_px * scale,
    padPx: style.box ? Math.max(style.outline_px, 2) * scale : 0,
  }
}

/** A caption moved in the frame (`pos`, fractions of the frame) is centred on that point, as the ASS
 *  writer's {\an5\pos(x,y)} centres it for libass; without `pos` the style places it, as before. */
// A track's Caption position may give another anchor (owner amendment A3): 7 8 9 top, 4 5 6 middle,
// 1 2 3 bottom (left, centre, right), as the writer's {\anN\pos(x,y)}; the lines align to that side. In
// box mode the box's side padding lies outside the anchored text, as libass draws it.
export function overlayStyles(style: CaptionStyle, g: OverlayGeometry, pos?: TrackPos | null): { block: CSSProperties; text: CSSProperties } {
  const a = pos?.anchor ?? 5
  const col = (a - 1) % 3, row = a >= 7 ? 0 : a >= 4 ? 1 : 2
  const block: CSSProperties = pos
    ? { position: 'absolute', left: `${pos.x * 100}%`, top: `${pos.y * 100}%`, width: 'max-content', pointerEvents: 'none',
        transform: `translate(${['0%', '-50%', '-100%'][col]}, ${['0%', '-50%', '-100%'][row]})`,
        textAlign: (['left', 'center', 'right'] as const)[col],
        ...(col !== 1 && g.padPx > 0 ? { marginLeft: col === 0 ? -g.padPx : g.padPx } : {}) }
    :{ position: 'absolute', left: g.sidePx, right: g.sidePx, textAlign: 'center', pointerEvents: 'none',
        ...(style.position === 'bottom' ? { bottom: g.marginPx } : style.position === 'top' ? { top: g.marginPx } : { top: '50%', transform: 'translateY(-50%)' }) }
  const text: CSSProperties = {
    fontFamily: captionFontFamily(style.font), fontWeight: style.bold ? 700 : 400, fontSize: `${g.fontPx}px`,
    lineHeight: `${g.lineHeightPx}px`, color: style.color, whiteSpace: 'pre',
    ...(style.box
      ? { background: rgba(style.box_color, style.box_opacity), padding: `0 ${g.padPx}px`, boxDecorationBreak: 'clone', WebkitBoxDecorationBreak: 'clone' }
      : g.strokePx > 0 ? { WebkitTextStroke: `${2 * g.strokePx}px ${style.outline}`, paintOrder: 'stroke fill' } : {}),
  }
  return { block, text }
}

export interface OverlayRun { text: string; fontFamily: string; fontSize: string }

/** The cue text as font runs, like the ASS writer's {\fn…} runs: each run is
 *  drawn in its own family at that family's ASS→CSS ratio (libass sizes every
 *  font by its own winAscent + winDescent, so a CSS fallback at the style
 *  font's size would draw Chinese about 20% too large). Characters no bundled
 *  font covers stay in the style font (shown as boxes or a system font, as warned). */
export function overlayRuns(text: string, style: CaptionStyle, cov: FontCoverage | null, g: OverlayGeometry): OverlayRun[] {
  return fontRuns(text, style.font, cov).map(([t, fam]) => {
    const f = (fam ?? style.font) as CaptionStyle['font']
    return { text: t, fontFamily: captionFontFamily(f), fontSize: `${style.size * ASS_TO_CSS[f] * g.scale}px` }
  })
}

/** The visible cue of every shown caption track at the playhead. */
/** The caption shown on each visible caption track at `atUs`, with where it is centred: `pos` is its own
 *  position, else its track's (owner amendment A3), else null (the style's place); `own` says which. */
export function visibleCaptions(doc: Timeline, atUs: number): { track: CaptionTrack; text: string; id: string; pos: TrackPos | null; own: boolean }[] {
  const out: { track: CaptionTrack; text: string; id: string; pos: TrackPos | null; own: boolean }[] = []
  for (const t of captionTracks(doc)) {
    if (t.hidden) continue
    const c = cueAt(t, atUs)
    if (c) out.push({ track: t, text: c.text, id: c.id, pos: resolvedPos(t, c), own: !!c.pos })
  }
  return out
}

/** The centre a dragged caption block may take so that the whole block stays in the frame: `w`×`h` is the
 *  block and `fw`×`fh` the frame (any unit). A block larger than the frame is centred on that axis. */
export function clampCaptionPos(p: CuePos, w: number, h: number, fw: number, fh: number): CuePos {
  const axis = (v: number, size: number, frame: number) => {
    if (frame <= 0) return 0.5
    const half = size / 2 / frame
    return half >= 0.5 ? 0.5 : Math.min(1 - half, Math.max(half, v))
  }
  return { x: axis(p.x, w, fw), y: axis(p.y, h, fh) }
}
