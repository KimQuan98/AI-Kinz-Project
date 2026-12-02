import { describe, expect, it } from 'vitest'
import { MAX_PPS, MIN_PPS, fitPps, wheelFactor, xOf, zoomAt } from './zoom'

// The time under the pointer before a zoom, and where it is drawn after.
function anchor(pps: number, scroll: number, x: number, factor: number, maxScroll = Infinity) {
  const tUs = ((scroll + x) / pps) * 1e6
  const r = zoomAt(pps, scroll, x, factor, maxScroll)
  return { tUs, after: xOf(tUs, r.pps, r.scroll), r }
}

describe('pointer-anchored zoom', () => {
  it('keeps the time under the pointer at the same x (in the middle of a long timeline)', () => {
    for (const [pps, scroll, x, f] of [[40, 5000, 300, 1.15], [40, 5000, 300, 1 / 1.15], [12, 800, 950, 2], [150, 20000, 10, 0.5]] as const) {
      const a = anchor(pps, scroll, x, f)
      expect(a.after).toBeCloseTo(x, 6)
    }
  })
  it('example from the review: 02:35 under the pointer stays under the pointer', () => {
    const pps = 40, x = 420
    const scroll = 155 * pps - x                         // 155 s = 02:35 is at x
    const a = anchor(pps, scroll, x, 3)
    expect(a.tUs).toBeCloseTo(155e6, 3)
    expect(a.after).toBeCloseTo(x, 6)
    expect(a.r.pps).toBe(120)
  })
  it('at the zoom limits the scale stops changing and nothing jumps', () => {
    const top = anchor(MAX_PPS, 30000, 500, 1.15)
    expect(top.r.pps).toBe(MAX_PPS)
    expect(top.r.scroll).toBeCloseTo(30000, 6)
    expect(top.after).toBeCloseTo(500, 6)
    const bottom = anchor(MIN_PPS, 2000, 500, 1 / 1.15)
    expect(bottom.r.pps).toBe(MIN_PPS)
    expect(bottom.after).toBeCloseTo(500, 6)
    const toLimit = anchor(MAX_PPS / 1.1, 30000, 500, 2)      // clamped part-way: still anchored
    expect(toLimit.r.pps).toBe(MAX_PPS)
    expect(toLimit.after).toBeCloseTo(500, 6)
  })
  it('near the start: zooming in stays anchored', () => {
    for (const x of [0, 1, 37, 250]) {
      const a = anchor(40, 0, x, 1.5)
      expect(a.after).toBeCloseTo(x, 6)
      expect(a.r.scroll).toBeGreaterThanOrEqual(0)
    }
  })
  it('near the start: zooming out keeps 0:00 at the left edge (scroll cannot go below 0)', () => {
    const a = anchor(40, 0, 300, 0.5)
    expect(a.r.scroll).toBe(0)
    expect(xOf(0, a.r.pps, a.r.scroll)).toBe(0)
    const b = anchor(40, 100, 300, 0.5)                    // would need scroll −50: clamped
    expect(b.r.scroll).toBe(0)
  })
  it('respects the maximum scroll', () => {
    const a = anchor(40, 900, 300, 1 / 1.15, 500)
    expect(a.r.scroll).toBeLessThanOrEqual(500)
  })
})

describe('wheel and fit', () => {
  it('wheel up zooms in, wheel down zooms out, symmetric', () => {
    expect(wheelFactor(-100)).toBeCloseTo(1.15)
    expect(wheelFactor(100)).toBeCloseTo(1 / 1.15)
    expect(wheelFactor(-100) * wheelFactor(100)).toBeCloseTo(1)
  })
  it('zoom to fit shows the whole sequence (at least 10 s), within the limits', () => {
    expect(fitPps(60e6, 1200)).toBeCloseTo((1200 * 0.95) / 60)
    expect(fitPps(1e6, 1200)).toBeCloseTo((1200 * 0.95) / 10)
  })
  it('zoom to fit a 16:13 recording and a 4-hour sequence: the last frame is on screen', () => {
    for (const [durUs, width] of [[(16 * 60 + 13) * 1e6, 1000], [4 * 3600e6, 1000], [4 * 3600e6, 400], [4 * 3600e6, 2400]] as const) {
      const pps = fitPps(durUs, width)
      expect(pps).toBeGreaterThan(MIN_PPS)                       // not held up by the floor
      const endX = xOf(durUs, pps, 0)
      expect(endX).toBeLessThanOrEqual(width)
      expect(endX).toBeGreaterThan(width * 0.9)                  // and it is not zoomed out further than needed
    }
    expect(fitPps((16 * 60 + 13) * 1e6, 1000)).toBeCloseTo(950 / 973, 6)   // ≈ 0.98 px/s
  })
  it('the wheel keeps working after fitting a long sequence', () => {
    const fit = fitPps(4 * 3600e6, 1000)
    const tUs = 2 * 3600e6                                         // 2:00:00 under the pointer
    const x = xOf(tUs, fit, 0)
    let pps = fit, scroll = 0
    for (let i = 0; i < 10; i++) ({ pps, scroll } = zoomAt(pps, scroll, x, wheelFactor(-100)))
    expect(pps).toBeCloseTo(fit * 1.15 ** 10, 6)
    expect(xOf(tUs, pps, scroll)).toBeCloseTo(x, 6)                // still anchored
    for (let i = 0; i < 10; i++) ({ pps, scroll } = zoomAt(pps, scroll, x, wheelFactor(100)))
    expect(pps).toBeCloseTo(fit, 6)                                // and back out again
    for (let i = 0; i < 200; i++) ({ pps, scroll } = zoomAt(pps, scroll, x, wheelFactor(100)))
    expect(pps).toBe(MIN_PPS)
  })
})
