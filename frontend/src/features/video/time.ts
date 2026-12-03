// Frame maths — the same integer formulas as studio_api/video/timebase.py
// (PHASE3_PLAN §4.2.1). BigInt keeps 4-hour timelines at 240 fps exact.
import type { Fps } from '../../types/video'

const US = 1_000_000n

/** F(t): the frame containing time t (µs), halves rounding up. */
export function frameOf(tUs: number, fps: Fps): number {
  const t = BigInt(Math.round(tUs)), n = BigInt(fps.num), d = BigInt(fps.den)
  return Number((2n * t * n + d * US) / (2n * d * US))
}

/** T(f): the first whole microsecond of frame f. */
export function timeOf(frame: number, fps: Fps): number {
  const f = BigInt(frame), n = BigInt(fps.num), d = BigInt(fps.den)
  return Number((f * d * US + n - 1n) / n)
}

export function fpsLabel(fps: Fps): string {
  const v = fps.num / fps.den
  return Number.isInteger(v) ? `${v} fps` : `${v.toFixed(3).replace(/0+$/, '')} fps`
}

/** h:mm:ss:ff — standard non-drop-frame timecode (frames counted at the
 *  nominal rate, e.g. 30 for 29.97), the convention most editors display. */
export function timecode(tUs: number, fps: Fps): string {
  const f = frameOf(tUs, fps)
  const nominal = Math.max(1, Math.round(fps.num / fps.den))
  const secs = Math.floor(f / nominal), ff = f % nominal
  const h = Math.floor(secs / 3600), m = Math.floor((secs % 3600) / 60), s = secs % 60
  const pad = (x: number, w = 2) => String(x).padStart(w, '0')
  return `${h}:${pad(m)}:${pad(s)}:${pad(ff, nominal > 99 ? 3 : 2)}`
}

/** Ruler label; shows tenths when ticks are less than a second apart. */
export function rulerLabel(seconds: number, step = 1): string {
  const whole = Math.floor(seconds + 1e-9)
  const m = Math.floor(whole / 60), s = whole % 60
  const frac = step < 1 ? `.${Math.round((seconds - whole) * 10)}` : ''
  const ss = `${String(s).padStart(2, '0')}${frac}`
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

/** A tick step (s) that keeps ruler labels at least ~80 px apart. */
export function tickStep(pxPerSecond: number): number {
  for (const step of [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600]) {
    if (step * pxPerSecond >= 80) return step
  }
  return 7200
}

/**
 * A typed time (Clip inspector time fields), in µs, or null if it cannot be
 * read. Accepted: the displayed timecode h:mm:ss:ff (frames at the nominal
 * rate, like `timecode`), or seconds as h:mm:ss.sss, m:ss.sss or s.sss.
 */
export function parseTime(text: string, fps: Fps): number | null {
  const s = text.trim()
  if (!s) return null
  const nominal = Math.max(1, Math.round(fps.num / fps.den))
  const parts = s.split(':')
  if (parts.some((p) => !/^\d+(\.\d+)?$/.test(p))) return null
  if (parts.length === 4) {
    if (parts.some((p) => p.includes('.'))) return null
    const [h, m, sec, ff] = parts.map(Number) as [number, number, number, number]
    if (m >= 60 || sec >= 60 || ff >= nominal) return null
    return timeOf((h * 3600 + m * 60 + sec) * nominal + ff, fps)
  }
  if (parts.length > 3) return null
  if (parts.slice(0, -1).some((p) => p.includes('.'))) return null
  const nums = parts.map(Number)
  if (nums.slice(1).some((v) => v >= 60)) return null
  const secs = nums.reduce((acc, v) => acc * 60 + v, 0)
  return Number.isFinite(secs) ? Math.round(secs * 1e6) : null
}
