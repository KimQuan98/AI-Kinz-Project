// M8 S3 owner-approved Quick preview corrections (PHASE3_M8_PLAN.md §4.0): pure rules
// behind the picture elements. The browser regression is tests/e2e/m8_s3_quick_preview.py.
import { describe, expect, it } from 'vitest'
import { PICTURE_TOLERANCE_S, pictureNeedsSeek } from './twoPlayer'

describe('S3-F1: a paused picture is not seeked to where it already is', () => {
  it('does not seek a paused element whose time already matches the playhead', () => {
    expect(pictureNeedsSeek(5, 5, false)).toBe(false)
    expect(pictureNeedsSeek(7.649241, 7.649241, false)).toBe(false)
    expect(pictureNeedsSeek(5.0004, 5, false)).toBe(false)              // within 1 ms
  })
  it('still makes the initial seek and follows a moved playhead while paused', () => {
    expect(pictureNeedsSeek(0, 5, false)).toBe(true)                    // a freshly loaded element
    expect(pictureNeedsSeek(5, 5 + 1 / 30, false)).toBe(true)           // one frame at 30 fps
    expect(pictureNeedsSeek(5, 5 + 1 / 240, false)).toBe(true)          // one frame at 240 fps
    expect(pictureNeedsSeek(5, 4.99, false)).toBe(true)
  })
  it('leaves the playing rule unchanged: re-seek only past the drift tolerance', () => {
    expect(PICTURE_TOLERANCE_S).toBe(0.3)
    expect(pictureNeedsSeek(5, 5.2, true)).toBe(false)
    expect(pictureNeedsSeek(5, 5.31, true)).toBe(true)
    expect(pictureNeedsSeek(5, 5, true)).toBe(false)
  })
})
