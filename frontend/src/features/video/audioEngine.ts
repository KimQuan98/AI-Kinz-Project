// One Web Audio graph per page for Quick preview.
//
// Browsers create an AudioContext "suspended" until the page has a user
// gesture, and media elements routed through it stay silent while it is
// suspended. unlockAudio() therefore has to be called synchronously from the
// click or keydown that starts playback (not later from an effect or an
// animation frame). Clip sources connect to `out` (master gain → meter →
// speakers); the meters let the browser tests measure real output levels.

let ctx: AudioContext | null = null
let master: GainNode | null = null
let meter: AnalyserNode | null = null

export function audioGraph(): { ctx: AudioContext; out: AudioNode } | null {
  if (!ctx) {
    try {
      const c = new AudioContext()
      master = c.createGain()
      meter = c.createAnalyser()
      meter.fftSize = 2048
      master.connect(meter).connect(c.destination)
      ctx = c
    } catch {
      return null
    }
  }
  return { ctx, out: master! }
}

/** Create/resume the audio context. Call it inside the user gesture. */
export function unlockAudio(): void {
  const g = audioGraph()
  if (g && g.ctx.state !== 'running') void g.ctx.resume().catch(() => { /* reported by audioState() */ })
}

export const audioState = (): AudioContextState | 'none' => ctx?.state ?? 'none'

export function newMeter(c: AudioContext): AnalyserNode {
  const a = c.createAnalyser()
  a.fftSize = 2048
  return a
}

/** RMS level (0–1) of what an analyser currently sees. */
export function level(a: AnalyserNode | null): number {
  if (!a) return 0
  const buf = new Float32Array(a.fftSize)
  a.getFloatTimeDomainData(buf)
  let sum = 0
  for (const v of buf) sum += v * v
  return Math.sqrt(sum / buf.length)
}

// Read-only diagnostics for the browser tests (window.__aikinzAudio()).
type Probe = () => Record<string, unknown>
let probe: Probe | null = null
export function setAudioProbe(p: Probe | null): void { probe = p }
if (typeof window !== 'undefined') {
  Object.defineProperty(window, '__aikinzAudio', {
    configurable: true,
    value: () => ({ state: audioState(), level: level(meter), ...(probe?.() ?? {}) }),
  })
}
