// Caption preview over Quick Preview (PHASE3_M6_PLAN.md §4.3); the geometry is in overlayGeometry.ts.
import { styleOf } from './captionCommands'
import type { CaptionFontState } from './captionFonts'
import { overlayGeometry, overlayRuns, overlayStyles, visibleCaptions } from './overlayGeometry'
import type { Timeline } from '../../types/video'

export function CaptionOverlay({ doc, playheadUs, frameH, fonts }: { doc: Timeline; playheadUs: number; frameH: number; fonts: CaptionFontState }) {
  const shown = visibleCaptions(doc, playheadUs)
  if (!frameH) return null
  return (
    <div className="qp-captions" data-testid="caption-overlay" aria-hidden="true">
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
      {fonts.status === 'failed' && shown.length > 0 && <span className="qp-caption-warn small">Caption font did not load: preview uses a fallback</span>}
    </div>
  )
}
