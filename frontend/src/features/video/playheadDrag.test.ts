// M5 final interaction: who gets a press on the track area, and the line's grab zone.
import { describe, expect, it } from 'vitest'
import { CLICK_SLOP_PX, PLAYHEAD_HIT_PX, nearPlayhead, trackPress } from './playheadDrag'

describe('playhead dragging over the tracks', () => {
  it('clips keep move/trim priority; Alt over a clip or any empty lane scrubs the playhead', () => {
    expect(trackPress(true, false)).toBe('clip')
    expect(trackPress(true, true)).toBe('scrub')
    expect(trackPress(false, false)).toBe('scrub')
    expect(trackPress(false, true)).toBe('scrub')
  })
  it('the line is grabbable within ±6 px (cursor hint); a press moving < 3 px is a click', () => {
    expect(PLAYHEAD_HIT_PX).toBe(6)
    expect(nearPlayhead(100, 100)).toBe(true)
    expect(nearPlayhead(106, 100)).toBe(true)
    expect(nearPlayhead(94, 100)).toBe(true)
    expect(nearPlayhead(107, 100)).toBe(false)
    expect(CLICK_SLOP_PX).toBe(3)
  })
})
