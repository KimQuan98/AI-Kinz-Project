// Timeline zoom maths (pure, unit-tested). The timeline's horizontal scale is
// pixels per second (pps); it never affects the viewer's picture.
//
// Pointer-anchored zoom: the time under the pointer stays at the same screen
// x. With x measured from the start of the time area (after the track
// headers) and `scroll` the time area's scrollLeft:
//     t = (scroll + x) / pps        newScroll = t · newPps − x
// The only exception is the left edge: scroll cannot go below 0, so zooming
// out near the start keeps 0:00 at the left edge instead.

// 0.02 px/s fits the 4-hour sequence limit into ~290 px, so Zoom to Fit can
// always show the whole sequence (a 16-minute recording in 1,000 px needs
// ~0.98 px/s). Every zoom path is multiplicative, so the wheel and the +/−
// buttons keep working the same way from any scale.
export const MIN_PPS = 0.02
export const MAX_PPS = 400
export const WHEEL_STEP = 1.15          // one wheel notch (≈100 px of deltaY) zooms 15 %

export const clampPps = (p: number) => Math.min(MAX_PPS, Math.max(MIN_PPS, p))

export interface ZoomResult { pps: number; scroll: number }

/** Zoom by `factor` around screen x (px from the start of the time area). */
export function zoomAt(pps: number, scroll: number, x: number, factor: number, maxScroll = Infinity): ZoomResult {
  const next = clampPps(pps * factor)
  const t = (scroll + x) / pps
  const raw = t * next - x
  return { pps: next, scroll: Math.max(0, Math.min(maxScroll, raw)) }
}

/** Zoom factor for a wheel event's deltaY (trackpads send small deltas). */
export function wheelFactor(deltaY: number): number {
  return Math.pow(WHEEL_STEP, -deltaY / 100)
}

/** pps that shows the whole sequence (at least 10 s) in `widthPx`. */
export function fitPps(durationUs: number, widthPx: number): number {
  const seconds = Math.max(10, durationUs / 1e6)
  return clampPps((Math.max(100, widthPx) * 0.95) / seconds)
}

/** Screen x of time t (µs) for a given pps and scroll. */
export const xOf = (tUs: number, pps: number, scroll: number) => (tUs / 1e6) * pps - scroll

/** Per-sequence view preferences (this browser only; never a revision). */
export interface ViewPrefs { pps: number; scrollLeft: number; scrollTop: number }

const key = (sid: string) => `aikinz.video.view.${sid}`

export function loadView(sid: string): ViewPrefs | null {
  try {
    const v = JSON.parse(window.localStorage.getItem(key(sid)) ?? 'null') as ViewPrefs | null
    if (v && Number.isFinite(v.pps) && Number.isFinite(v.scrollLeft) && Number.isFinite(v.scrollTop))
      return { pps: clampPps(v.pps), scrollLeft: Math.max(0, v.scrollLeft), scrollTop: Math.max(0, v.scrollTop) }
  } catch { /* storage unavailable */ }
  return null
}

export function saveView(sid: string, v: ViewPrefs): void {
  try { window.localStorage.setItem(key(sid), JSON.stringify(v)) } catch { /* ignore */ }
}
