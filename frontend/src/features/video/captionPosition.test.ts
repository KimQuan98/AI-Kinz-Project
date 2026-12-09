// A caption moved in the video frame (owner request before M6 S5): the cue's `pos` is the centre of its
// text block as fractions of the frame. Moving changes only the position; a cue without `pos` keeps the
// place its track style gives it, exactly as before.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { Timeline } from '../../types/video'
import { sameTimeline, type EditResult } from './commands'
import { addCuesAtOffset, captionTracks, mergeWithNext, setCuePosition, setCueText, splitCue, styleOf } from './captionCommands'
import { clampCaptionPos, overlayGeometry, overlayStyles, visibleCaptions } from './overlayGeometry'

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url))
const base = JSON.parse(readFileSync(join(ROOT, 'tests/fixtures/timeline/commands/base.json'), 'utf-8')) as { timeline: Timeline }
const ok = (r: EditResult): Timeline => { if (!r.ok) throw new Error(`expected success, got: ${r.error}`); return r.doc }
const cap = (doc: Timeline) => captionTracks(doc)[0]!
const S = 1_000_000
function withCues(): Timeline {
  const doc = structuredClone(base.timeline)
  cap(doc).cues = [
    { id: 'q_1', start_us: 0, end_us: 2 * S, text: 'First caption' },
    { id: 'q_2', start_us: 2 * S, end_us: 4 * S, text: 'Second caption' },
    { id: 'q_3', start_us: 4 * S, end_us: 6 * S, text: 'Third' },
  ]
  return doc
}
const cue = (doc: Timeline, id: string) => cap(doc).cues.find((c) => c.id === id)!

describe('setCuePosition', () => {
  it('stores the place as frame fractions and changes nothing else', () => {
    const d0 = withCues()
    const d1 = ok(setCuePosition(d0, 'q_2', { x: 0.25, y: 0.3 }))
    expect(cue(d1, 'q_2').pos).toEqual({ x: 0.25, y: 0.3 })
    const strip = (d: Timeline) => JSON.stringify(cap(d).cues.map(({ pos: _p, ...c }) => c))
    expect(strip(d1)).toBe(strip(d0))                                       // text, times, ids, order unchanged
    expect(cue(d1, 'q_1').pos).toBeUndefined()                             // other captions keep their place
    expect(cue(d1, 'q_3').pos).toBeUndefined()
    expect(JSON.stringify(d1.tracks.filter((t) => t.kind !== 'caption'))).toBe(JSON.stringify(d0.tracks.filter((t) => t.kind !== 'caption')))
    expect(cue(d0, 'q_2').pos).toBeUndefined()                             // the original document is untouched
  })
  it('keeps the value inside the frame and rounds it to 1/10,000', () => {
    const d = withCues()
    expect(cue(ok(setCuePosition(d, 'q_1', { x: -0.2, y: 1.7 })), 'q_1').pos).toEqual({ x: 0, y: 1 })
    expect(cue(ok(setCuePosition(d, 'q_1', { x: 0.123456, y: 0.987654 })), 'q_1').pos).toEqual({ x: 0.1235, y: 0.9877 })
    expect(setCuePosition(d, 'q_1', { x: Number.NaN, y: 0.5 }).ok).toBe(false)
  })
  it('the same place, or no place twice, is no edit (the same document)', () => {
    const d0 = withCues()
    expect(ok(setCuePosition(d0, 'q_1', null))).toBe(d0)
    const d1 = ok(setCuePosition(d0, 'q_1', { x: 0.4, y: 0.6 }))
    expect(ok(setCuePosition(d1, 'q_1', { x: 0.4, y: 0.6 }))).toBe(d1)
  })
  it('null puts the caption back in its style place: the document equals the one before the move', () => {
    const d0 = withCues()
    const d2 = ok(setCuePosition(ok(setCuePosition(d0, 'q_1', { x: 0.4, y: 0.6 })), 'q_1', null))
    expect('pos' in cue(d2, 'q_1')).toBe(false)
    expect(sameTimeline(d2, d0)).toBe(true)
  })
  it('is refused on a locked track and for an unknown caption', () => {
    const d = withCues()
    cap(d).locked = true
    expect(setCuePosition(d, 'q_1', { x: 0.5, y: 0.5 }).ok).toBe(false)
    expect(setCuePosition(withCues(), 'q_9', { x: 0.5, y: 0.5 }).ok).toBe(false)
  })
})

describe('other caption edits keep the place', () => {
  const moved = () => ok(setCuePosition(withCues(), 'q_1', { x: 0.3, y: 0.2 }))
  it('editing the text keeps it', () => {
    expect(cue(ok(setCueText(moved(), 'q_1', 'New text')), 'q_1').pos).toEqual({ x: 0.3, y: 0.2 })
  })
  it('both parts of a split stay where the caption was', () => {
    const d = ok(splitCue(moved(), 'q_1', S))
    expect(cap(d).cues.slice(0, 2).map((c) => c.pos)).toEqual([{ x: 0.3, y: 0.2 }, { x: 0.3, y: 0.2 }])
    expect(cap(d).cues[0]!.pos).not.toBe(cap(d).cues[1]!.pos)              // separate objects
  })
  it('a merge keeps the first caption\'s place', () => {
    expect(cue(ok(mergeWithNext(moved(), 'q_1')), 'q_1').pos).toEqual({ x: 0.3, y: 0.2 })
    const d = ok(setCuePosition(withCues(), 'q_2', { x: 0.9, y: 0.9 }))
    expect(cue(ok(mergeWithNext(d, 'q_1')), 'q_1').pos).toBeUndefined()
  })
  it('importing captions at an offset keeps the existing captions\' places', () => {
    const d = ok(addCuesAtOffset(moved(), cap(withCues()).id, [{ start_us: 0, end_us: S, text: 'Imported' }], 10 * S))
    expect(cue(d, 'q_1').pos).toEqual({ x: 0.3, y: 0.2 })
    expect(cap(d).cues.filter((c) => c.pos).length).toBe(1)
  })
})

describe('the preview overlay', () => {
  const st = styleOf(cap(withCues()))
  const g = overlayGeometry(st, 540, 1920, 1080)
  it('without a position the block is placed by the style, exactly as before', () => {
    const { block } = overlayStyles(st, g)
    expect(block).toEqual({ position: 'absolute', left: g.sidePx, right: g.sidePx, textAlign: 'center', pointerEvents: 'none', bottom: g.marginPx })
    expect(overlayStyles(st, g, null).block).toEqual(block)
    expect(overlayStyles({ ...st, position: 'top' }, g).block).toMatchObject({ top: g.marginPx })
  })
  it('a moved caption is centred on its point in percent of the frame (as \\an5\\pos centres it for libass)', () => {
    const { block, text } = overlayStyles(st, g, { x: 0.25, y: 0.3 })
    expect(block).toMatchObject({ position: 'absolute', left: '25%', top: '30%', transform: 'translate(-50%, -50%)', textAlign: 'center' })
    expect(block.bottom).toBeUndefined()
    expect(text).toEqual(overlayStyles(st, g).text)                         // same font, size, colours
  })
  it('visibleCaptions gives each shown caption\'s place', () => {
    const d = ok(setCuePosition(withCues(), 'q_2', { x: 0.7, y: 0.1 }))
    expect(visibleCaptions(d, 3 * S).map((v) => [v.id, v.pos])).toEqual([['q_2', { x: 0.7, y: 0.1 }]])
    expect(visibleCaptions(d, 1 * S).map((v) => [v.id, v.pos])).toEqual([['q_1', null]])
  })
})

describe('clampCaptionPos: the whole caption stays in the frame', () => {
  it('inside: unchanged', () => {
    expect(clampCaptionPos({ x: 0.5, y: 0.5 }, 200, 50, 960, 540)).toEqual({ x: 0.5, y: 0.5 })
  })
  it('at each edge the block touches the frame edge and no more', () => {
    const w = 200, h = 54, fw = 960, fh = 540
    const tl = clampCaptionPos({ x: -1, y: -1 }, w, h, fw, fh)
    expect(tl.x * fw - w / 2).toBeCloseTo(0, 9)
    expect(tl.y * fh - h / 2).toBeCloseTo(0, 9)
    const br = clampCaptionPos({ x: 2, y: 2 }, w, h, fw, fh)
    expect(br.x * fw + w / 2).toBeCloseTo(fw, 9)
    expect(br.y * fh + h / 2).toBeCloseTo(fh, 9)
  })
  it('a caption wider than the frame is centred across', () => {
    expect(clampCaptionPos({ x: 0.1, y: 0.5 }, 1000, 50, 960, 540).x).toBe(0.5)
  })
})
