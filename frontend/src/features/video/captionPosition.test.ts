// A caption moved in the video frame (owner request before M6 S5): the cue's `pos` is the centre of its
// text block as fractions of the frame. Moving changes only the position; a cue without `pos` keeps the
// place its track style gives it, exactly as before. The track position (owner amendment A3, style.pos)
// centres every caption of the track without a pos of its own; setting it clears the cues' own places.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import type { Timeline } from '../../types/video'
import { sameTimeline, type EditResult } from './commands'
import { addCaptionTrack, addCuesAtOffset, captionTracks, mergeWithNext, defaultPos, PRESETS, presetPos, resolvedPos, sequencePosition, setCaptionStyle, setCuePosition, setCueText, setSequencePosition, setTrackPosition, splitCue, styleOf } from './captionCommands'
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

describe('setTrackPosition: the track position in Style (owner amendment A3)', () => {
  const strip = (d: Timeline) => JSON.stringify(cap(d).cues.map(({ pos: _p, ...c }) => c))
  it('one edit centres every caption of the track at X / Y and changes nothing else', () => {
    const d0 = withCues()
    const d1 = ok(setTrackPosition(d0, cap(d0).id, { x: 0.5, y: 0.2 }))
    expect(styleOf(cap(d1)).pos).toEqual({ x: 0.5, y: 0.2 })
    expect(cap(d1).cues.map((c) => resolvedPos(cap(d1), c))).toEqual([{ x: 0.5, y: 0.2 }, { x: 0.5, y: 0.2 }, { x: 0.5, y: 0.2 }])
    expect(cap(d1).cues.every((c) => !('pos' in c))).toBe(true)              // stored once, on the style
    expect(strip(d1)).toBe(strip(d0))                                       // text, times, ids, order unchanged
    const { pos: _p, ...rest } = styleOf(cap(d1))
    expect(rest).toEqual(styleOf(cap(d0)))                                  // the rest of the style unchanged
    expect(JSON.stringify(d1.tracks.filter((t) => t.kind !== 'caption'))).toBe(JSON.stringify(d0.tracks.filter((t) => t.kind !== 'caption')))
    expect(styleOf(cap(d0)).pos).toBeUndefined()                            // the original document is untouched
  })
  it('captions dragged before adopt it: their own places are cleared in the same edit', () => {
    let d = ok(setCuePosition(withCues(), 'q_1', { x: 0.1, y: 0.1 }))
    d = ok(setCuePosition(d, 'q_3', { x: 0.9, y: 0.9 }))
    const d1 = ok(setTrackPosition(d, cap(d).id, { x: 0.4, y: 0.7 }))
    expect(cap(d1).cues.map((c) => c.pos)).toEqual([undefined, undefined, undefined])
    expect(visibleCaptions(d1, 1 * S)[0]!.pos).toEqual({ x: 0.4, y: 0.7 })
    expect(visibleCaptions(d1, 5 * S)[0]!.pos).toEqual({ x: 0.4, y: 0.7 })
    // the same X / Y again still clears places dragged since
    const d2 = ok(setCuePosition(d1, 'q_2', { x: 0.2, y: 0.2 }))
    expect(cue(ok(setTrackPosition(d2, cap(d2).id, { x: 0.4, y: 0.7 })), 'q_2').pos).toBeUndefined()
  })
  it('a caption dragged afterwards overrides it for that caption only', () => {
    const d1 = ok(setTrackPosition(withCues(), cap(withCues()).id, { x: 0.5, y: 0.2 }))
    const d2 = ok(setCuePosition(d1, 'q_2', { x: 0.8, y: 0.6 }))
    expect(visibleCaptions(d2, 3 * S).map((v) => [v.pos, v.own])).toEqual([[{ x: 0.8, y: 0.6 }, true]])
    expect(visibleCaptions(d2, 1 * S).map((v) => [v.pos, v.own])).toEqual([[{ x: 0.5, y: 0.2 }, false]])
    expect(styleOf(cap(d2)).pos).toEqual({ x: 0.5, y: 0.2 })
    // the caption's own Default returns it to the track position
    expect(visibleCaptions(ok(setCuePosition(d2, 'q_2', null)), 3 * S)[0]!.pos).toEqual({ x: 0.5, y: 0.2 })
  })
  it('null restores the style place for every caption: the document equals the one before', () => {
    const d0 = withCues()
    let d = ok(setTrackPosition(d0, cap(d0).id, { x: 0.3, y: 0.3 }))
    d = ok(setCuePosition(d, 'q_1', { x: 0.9, y: 0.1 }))
    const d2 = ok(setTrackPosition(d, cap(d).id, null))
    expect('pos' in cap(d2).style).toBe(false)
    expect(sameTimeline(d2, d0)).toBe(true)
    expect(visibleCaptions(d2, 1 * S)[0]!.pos).toBeNull()
  })
  it('nothing to change is no edit; values are kept in the frame; locked or unknown tracks are refused', () => {
    const d0 = withCues()
    const id = cap(d0).id
    expect(ok(setTrackPosition(d0, id, null))).toBe(d0)
    const d1 = ok(setTrackPosition(d0, id, { x: 0.5, y: 0.5 }))
    expect(ok(setTrackPosition(d1, id, { x: 0.5, y: 0.5 }))).toBe(d1)
    expect(styleOf(cap(ok(setTrackPosition(d0, id, { x: -1, y: 1.23456 })))).pos).toEqual({ x: 0, y: 1 })
    expect(styleOf(cap(ok(setTrackPosition(d0, id, { x: 0.123456, y: 0.5 })))).pos).toEqual({ x: 0.1235, y: 0.5 })
    expect(setTrackPosition(d0, id, { x: Number.POSITIVE_INFINITY, y: 0.5 }).ok).toBe(false)
    expect(setTrackPosition(d0, 'nope', { x: 0.5, y: 0.5 }).ok).toBe(false)
    const dl = withCues(); cap(dl).locked = true
    expect(setTrackPosition(dl, cap(dl).id, { x: 0.5, y: 0.5 }).ok).toBe(false)
  })
  it('other style edits keep the track position; other caption tracks are not changed', () => {
    const d0 = ok(addCaptionTrack(withCues()))
    const [a, b] = captionTracks(d0)
    const d1 = ok(setTrackPosition(d0, a!.id, { x: 0.5, y: 0.2 }))
    expect(styleOf(captionTracks(ok(setCaptionStyle(d1, a!.id, { size: 70 })))[0]!).pos).toEqual({ x: 0.5, y: 0.2 })
    expect(JSON.stringify(captionTracks(d1)[1])).toBe(JSON.stringify(b))
  })
})

describe('setSequencePosition: the Caption position section moves every caption in the sequence', () => {
  const twoTracks = () => {
    const d = ok(addCaptionTrack(withCues()))
    captionTracks(d)[1]!.cues = [{ id: 'q_9', start_us: 0, end_us: S, text: 'Other track', pos: { x: 0.9, y: 0.1 } }]
    return d
  }
  it('one edit places every caption of every caption track and clears their own places', () => {
    const d0 = ok(setCuePosition(twoTracks(), 'q_1', { x: 0.1, y: 0.1 }))
    const d1 = ok(setSequencePosition(d0, { x: 0.5, y: 0.2 }))
    for (const t of captionTracks(d1)) {
      expect(styleOf(t).pos).toEqual({ x: 0.5, y: 0.2 })
      expect(t.cues.every((c) => !('pos' in c))).toBe(true)
    }
    expect(visibleCaptions(d1, 0.5 * S).map((v) => v.pos)).toEqual([{ x: 0.5, y: 0.2 }, { x: 0.5, y: 0.2 }])
    expect(sequencePosition(d1)).toEqual({ pos: { x: 0.5, y: 0.2 }, mixed: false, locked: 0, own: 0 })
    const strip = (d: Timeline) => JSON.stringify(captionTracks(d).map((t) => t.cues.map(({ pos: _p, ...c }) => c)))
    expect(strip(d1)).toBe(strip(d0))                                       // text, times, ids, tracks unchanged
  })
  it('a caption dragged afterwards moves alone; null restores the document from before', () => {
    const d0 = twoTracks()
    const d1 = ok(setSequencePosition(d0, { x: 0.5, y: 0.2 }))
    const d2 = ok(setCuePosition(d1, 'q_2', { x: 0.7, y: 0.6 }))
    expect(sequencePosition(d2).own).toBe(1)
    expect(visibleCaptions(d2, 3 * S)[0]!.pos).toEqual({ x: 0.7, y: 0.6 })
    expect(visibleCaptions(d2, 1 * S)[0]!.pos).toEqual({ x: 0.5, y: 0.2 })
    const d3 = ok(setSequencePosition(d2, null))
    expect(captionTracks(d3).every((t) => !('pos' in t.style) && t.cues.every((c) => !c.pos))).toBe(true)
    const noOwn = structuredClone(d0); for (const t of captionTracks(noOwn)) for (const c of t.cues) delete c.pos
    expect(sameTimeline(d3, noOwn)).toBe(true)
  })
  it('locked tracks are left alone and reported; all locked is refused; no change is no edit', () => {
    const d0 = twoTracks()
    captionTracks(d0)[1]!.locked = true
    const d1 = ok(setSequencePosition(d0, { x: 0.3, y: 0.3 }))
    expect(styleOf(captionTracks(d1)[0]!).pos).toEqual({ x: 0.3, y: 0.3 })
    expect(JSON.stringify(captionTracks(d1)[1])).toBe(JSON.stringify(captionTracks(d0)[1]))
    expect(sequencePosition(d1)).toMatchObject({ pos: { x: 0.3, y: 0.3 }, locked: 1 })
    expect(ok(setSequencePosition(d1, { x: 0.3, y: 0.3 }))).toBe(d1)
    captionTracks(d0)[0]!.locked = true
    expect(setSequencePosition(d0, { x: 0.5, y: 0.5 }).ok).toBe(false)
  })
  it('tracks placed differently are reported as mixed', () => {
    const d = twoTracks()
    const [a] = captionTracks(d)
    expect(sequencePosition(d)).toMatchObject({ pos: null, mixed: false, own: 1 })
    expect(sequencePosition(ok(setTrackPosition(d, a!.id, { x: 0.5, y: 0.5 })))).toMatchObject({ pos: null, mixed: true })
  })
})

describe('presets: each caption block corner, edge or centre at the safe margins', () => {
  const st = styleOf(cap(withCues()))                                       // bottom, margin 60, size 54
  it('nine presets in grid order, each at the side margin (5%) and the vertical margin', () => {
    expect(PRESETS.map((p) => p.anchor)).toEqual([7, 8, 9, 4, 5, 6, 1, 2, 3])
    const mv = Math.round(60 / 1080 * 10_000) / 10_000
    expect(presetPos(7, st, 1080)).toEqual({ x: 0.05, y: mv, anchor: 7 })
    expect(presetPos(9, st, 1080)).toEqual({ x: 0.95, y: mv, anchor: 9 })
    expect(presetPos(5, st, 1080)).toEqual({ x: 0.5, y: 0.5 })                 // centre: no anchor stored
    expect(presetPos(1, st, 1080)).toEqual({ x: 0.05, y: Math.round((1 - 60 / 1080) * 10_000) / 10_000, anchor: 1 })
    expect(presetPos(3, st, 1080).x).toBe(0.95)
  })
  it('the default is the style place as a preset: Bottom = bottom centre, Middle = centre, Top = top centre', () => {
    expect(defaultPos(st, 1080)).toEqual(presetPos(2, st, 1080))
    expect(defaultPos({ ...st, position: 'middle' }, 1080)).toEqual({ x: 0.5, y: 0.5 })
    expect(defaultPos({ ...st, position: 'top' }, 1080)).toEqual(presetPos(8, st, 1080))
  })
  it('the track position keeps the anchor; anchor 5 is not stored; a bad anchor is refused', () => {
    const d0 = withCues(); const id = cap(d0).id
    expect(styleOf(cap(ok(setTrackPosition(d0, id, presetPos(7, st, 1080))))).pos).toEqual(presetPos(7, st, 1080))
    expect(styleOf(cap(ok(setTrackPosition(d0, id, { x: 0.5, y: 0.5, anchor: 5 })))).pos).toEqual({ x: 0.5, y: 0.5 })
    expect(setTrackPosition(d0, id, { x: 0.5, y: 0.5, anchor: 10 as never }).ok).toBe(false)
    const d1 = ok(setTrackPosition(d0, id, presetPos(7, st, 1080)))
    expect(ok(setTrackPosition(d1, id, presetPos(7, st, 1080)))).toBe(d1)           // the same preset again: no edit
    expect(ok(setTrackPosition(d1, id, { ...presetPos(7, st, 1080), anchor: 8 }))).not.toBe(d1)   // another anchor: an edit
    expect(resolvedPos(cap(d1), cue(d1, 'q_1'))).toEqual(presetPos(7, st, 1080))
  })
  it('the overlay anchors the block on its corner, edge or centre and aligns the lines to that side', () => {
    const g = overlayGeometry(st, 540, 1920, 1080)
    expect(overlayStyles(st, g, { x: 0.05, y: 0.05, anchor: 7 }).block).toMatchObject({ left: '5%', top: '5%', transform: 'translate(0%, 0%)', textAlign: 'left' })
    expect(overlayStyles(st, g, { x: 0.95, y: 0.95, anchor: 3 }).block).toMatchObject({ transform: 'translate(-100%, -100%)', textAlign: 'right' })
    expect(overlayStyles(st, g, { x: 0.95, y: 0.5, anchor: 6 }).block).toMatchObject({ transform: 'translate(-100%, -50%)', textAlign: 'right' })
    expect(overlayStyles(st, g, { x: 0.5, y: 0.5 }).block).toMatchObject({ transform: 'translate(-50%, -50%)', textAlign: 'center' })
    const box = { ...st, box: true, outline_px: 8 }
    const gb = overlayGeometry(box, 540, 1920, 1080)
    expect(overlayStyles(box, gb, { x: 0.05, y: 0.05, anchor: 7 }).block.marginLeft).toBe(-gb.padPx)   // the box pads outside
    expect(overlayStyles(box, gb, { x: 0.95, y: 0.05, anchor: 9 }).block.marginLeft).toBe(gb.padPx)
  })
  it('a preset for the whole sequence places every caption of every track with that anchor', () => {
    const d = ok(setSequencePosition(ok(addCaptionTrack(withCues())), presetPos(9, st, 1080)))
    expect(captionTracks(d).map((t) => styleOf(t).pos)).toEqual([presetPos(9, st, 1080), presetPos(9, st, 1080)])
    expect(sequencePosition(d).pos).toEqual(presetPos(9, st, 1080))
    expect(sequencePosition(ok(setTrackPosition(d, captionTracks(d)[1]!.id, presetPos(7, st, 1080)))).mixed).toBe(true)
  })
})
