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

// ── M6 S3: master gain and one bus per audio track ────────────────────────
// clip gain → track bus (duck gain → track meter) → master gain → master meter.
// The track's own gain is part of the clip gain (gainAt), as before; the bus
// carries the analysis-based ducking (the same steps as the render graph) and
// the track meter.

export interface TrackBus { duck: GainNode; meter: AnalyserNode }
const buses = new Map<string, TrackBus>()

export function trackBus(trackId: string): TrackBus | null {
  const g = audioGraph()
  if (!g) return null
  let b = buses.get(trackId)
  if (!b) {
    const duck = g.ctx.createGain()
    const m = newMeter(g.ctx)
    duck.connect(m).connect(g.out)
    b = { duck, meter: m }
    buses.set(trackId, b)
  }
  return b
}

/** Forget the buses of tracks that no longer exist. */
export function pruneBuses(keep: Set<string>): void {
  for (const [id, b] of buses) if (!keep.has(id)) { b.duck.disconnect(); b.meter.disconnect(); buses.delete(id) }
}

const dbToLin = (db: number) => Math.pow(10, db / 20)

/** Set a gain at the current audio time (a held step, like the render graph). */
export function setStep(node: GainNode, db: number): void {
  const c = node.context
  const v = dbToLin(db)
  if (Math.abs(node.gain.value - v) < 1e-6) return
  node.gain.cancelScheduledValues(c.currentTime)
  node.gain.setValueAtTime(v, c.currentTime)
}

export function setMasterGain(db: number): void {
  if (!audioGraph() || !master) return
  setStep(master, db)
}

/** dBFS of an RMS level (−∞ → −100). */
export const levelDb = (rms: number) => (rms > 0 ? Math.max(-100, 20 * Math.log10(rms)) : -100)
export const masterLevel = (): number => level(meter)
export const trackLevel = (trackId: string): number => level(buses.get(trackId)?.meter ?? null)
export const trackDuckDb = (trackId: string): number => {
  const b = buses.get(trackId)
  return b ? Math.round(levelDb(b.duck.gain.value) * 100) / 100 : 0
}
export const masterGainDb = (): number => (master ? Math.round(levelDb(master.gain.value) * 100) / 100 : 0)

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
    value: () => ({ state: audioState(), level: level(meter), master_gain_db: masterGainDb(),
      tracks: Object.fromEntries([...buses].map(([id, b]) => [id, { level: level(b.meter), duck_db: trackDuckDb(id) }])),
      ...(probe?.() ?? {}) }),
  })
}
