// Playhead dragging over the track area (M5 final interaction, pure and unit-tested).
//
// No element is laid over the tracks to catch the pointer (an earlier strip along
// the line swallowed media dropped from the bin). Instead the existing handlers
// decide: an empty lane scrubs the playhead from the press point; a clip is
// edited as usual unless Alt is held, which scrubs the playhead instead.

/** Half-width of the line's grab zone on an empty lane, in px (for the cursor hint). */
export const PLAYHEAD_HIT_PX = 6

/** A press on the track area: what the gesture does. */
export type TrackPress = 'scrub' | 'clip'

/** Clips keep move/trim priority; Alt over a clip requests the playhead. Empty lanes scrub. */
export function trackPress(onClip: boolean, altKey: boolean): TrackPress {
  return onClip && !altKey ? 'clip' : 'scrub'
}

/** Is x (px within the lane) on the playhead line's grab zone? Used for the ew-resize cursor hint. */
export function nearPlayhead(xPx: number, playheadPx: number, tol = PLAYHEAD_HIT_PX): boolean {
  return Math.abs(xPx - playheadPx) <= tol
}

/** A press that moves less than this is a click (an empty-lane click still clears the selection). */
export const CLICK_SLOP_PX = 3
