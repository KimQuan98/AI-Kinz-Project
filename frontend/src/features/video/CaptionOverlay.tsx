// Caption preview over Quick Preview (PHASE3_M6_PLAN.md §4.3); the geometry is in overlayGeometry.ts.
// The faces the visible captions use are loaded on demand (captionFonts.ts);
// until they are, the overlay says the preview is not yet accurate.
import { styleOf } from './captionCommands'
import { type CaptionFontState, facesFor, useCaptionFaces } from './captionFonts'
import { overlayGeometry, overlayRuns, overlayStyles, visibleCaptions } from './overlayGeometry'
import type { Timeline } from '../../types/video'

export function CaptionOverlay({ doc, playheadUs, frameH, fonts }: { doc: Timeline; playheadUs: number; frameH: number; fonts: CaptionFontState }) {
  const shown = visibleCaptions(doc, playheadUs)
  const faces = useCaptionFaces(fonts, facesFor(shown, fonts.coverage))   // keyed by face, so a new array each render is fine
  if (!frameH) return null
  return (
    <div className="qp-captions" data-testid="caption-overlay" aria-hidden="true" data-fonts={shown.length ? faces.status : 'idle'}>
      {shown.map(({ track, text, id }) => {
        const st = styleOf(track)
        const g = overlayGeometry(st, frameH, doc.settings.width, doc.settings.height)
        const { block, text: css } = overlayStyles(st, g)
        return (
          <div key={track.id} className="qp-caption" style={block} data-cue-overlay={id} data-font={st.font}>
            <span className="qp-caption-text" style={css}>{overlayRuns(text, st, fonts.coverage, g).map((r, i) => (
              <span key={i} style={{ fontFamily: r.fontFamily, fontSize: r.fontSize }}>{r.text}</span>))}</span>
          </div>
        )
      })}
      {shown.length > 0 && faces.status === 'loading' && <span className="qp-caption-warn small">Loading caption font…</span>}
      {shown.length > 0 && faces.status === 'failed' && (
        <span className="qp-caption-warn small" data-testid="caption-font-failed">Caption font did not load ({faces.failed.join(', ')}): the preview uses a fallback and is not accurate</span>)}
      {shown.length > 0 && fonts.status === 'failed' && <span className="qp-caption-warn small">Caption fonts could not be read: the preview uses a fallback</span>}
    </div>
  )
}
