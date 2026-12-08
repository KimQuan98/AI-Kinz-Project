// Pointer zones of a timeline clip.

/** Width of a clip's trim handles at normal zoom. */
export const EDGE_PX = 7

/** Width of a clip's trim zones: EDGE_PX, but never more than a quarter of the clip, so the middle of a
 *  narrow clip (low zoom) always moves it and only its very ends trim (owner request after M6 S4: before,
 *  a clip under 14 px was all trim zone and could not be moved). */
export function edgeZonePx(clipPx: number): number {
  return Math.max(1, Math.min(EDGE_PX, Math.floor(clipPx / 4)))
}
