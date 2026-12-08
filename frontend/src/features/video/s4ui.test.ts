// M6 S4 owner UI follow-up: caption list heading, a transcription session per caption track, and field help
// in information icons with aligned fields. Behaviour is checked in the browser (tests/e2e/phase3_m6_s4_ui.py);
// these pin the pieces that are plain code.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { placeTip } from '../../components/tipPlacement'

const src = (f: string) => readFileSync(join(__dirname, f), 'utf8')

describe('tooltip placement never leaves the viewport', () => {
  const vw = 1600, vh = 1000, w = 280, h = 90
  const icon = (left: number, top: number) => ({ left, top, bottom: top + 18, width: 18 })
  it.each([
    ['middle', icon(800, 400)], ['right edge', icon(1585, 400)], ['left edge', icon(0, 400)],
    ['bottom edge', icon(800, 975)], ['bottom-right corner', icon(1590, 980)], ['top-left corner', icon(2, 0)],
  ])('%s', (_name, b) => {
    const p = placeTip(b, w, h, vw, vh)
    expect(p.left).toBeGreaterThanOrEqual(8)
    expect(p.left + w).toBeLessThanOrEqual(vw - 8)
    expect(p.top).toBeGreaterThanOrEqual(8)
    expect(p.top + h).toBeLessThanOrEqual(vh - 8)
  })
  it('goes above the icon when there is no room below, and never covers it', () => {
    const p = placeTip(icon(800, 950), w, h, vw, vh)
    expect(p.above).toBe(true)
    expect(p.top + h).toBeLessThanOrEqual(950)
    const q = placeTip(icon(800, 300), w, h, vw, vh)
    expect(q.above).toBe(false)
    expect(q.top).toBeGreaterThanOrEqual(318)
  })
})

describe('the Captions tab', () => {
  const ed = src('CaptionEditor.tsx')
  const tp = src('TranscribePanel.tsx')
  it('the caption list heading is the selected track’s name and count', () => {
    expect(ed).toContain('data-testid="caption-list-heading">{track.name} ({track.cues.length})</h4>')
    expect(ed).not.toContain('>Captions ({track.cues.length})<')
  })
  it('every transcription request, load and clear names the selected caption track', () => {
    expect(tp).toContain('api.transcript(mid, ses)')
    expect(tp).toContain('vad_filter: vad, quiet_speech: quiet, ...session })')
    expect(tp).toContain('api.clearTranscript(src.media.id, session)')
    expect(tp).toContain('transcript_id: transcript.id })')
    expect(tp).toMatch(/caption_track_id: track\.id/)
  })
  it('the fields use one row layout with help in information icons, and no help paragraphs remain', () => {
    for (const label of ['File', 'Spoken language', 'Model', 'Quality', 'Skip parts without speech', 'Include quiet speech']) {
      expect(tp).toMatch(new RegExp(`<FieldRow label="${label}"[^>]*help=`))
    }
    expect(ed).toMatch(/<FieldRow label="Caption track"[^>]*help=/)
    expect(ed).toMatch(/<FieldRow label="Track language"[^>]*help=/)
    expect(tp).not.toContain('id="asr-quiet-hint"')
    expect(tp).not.toContain('id="asr-language-hint"')
    expect(ed).not.toContain('cap-lang-help')
  })
})
