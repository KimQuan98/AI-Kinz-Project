// Analysis-based ducking (PHASE3_M6_PLAN §6.3; C6). The TypeScript twin of
// studio_api/video/duck.py: the music is lowered where the M4 analysis found
// speech (or, when any relevant clip lacks Silero, energy-based sound) in the
// dialogue that can actually be heard under it. Never a live sidechain
// compressor. Integer samples and the same half-up rounding as Python, so
// both give identical breakpoints, steps, status and `missing` lists on
// tests/fixtures/duck/*.json.
import type { AudioItem, AudioTrack, Timeline } from '../../types/video'
import { itemEnd } from './commands'
import * as loops from './loops'

export const SILENT_DB = -60
export const MERGE_GAP_US = 300_000
export const STEP_US = 10_000
const R_SCALE = 100_000
const SILERO_PREFIX = 'Silero'

export type Range = [number, number]
/** The "planning" part of a current-version M4 analysis (only what ducking reads). */
export interface PlanningSound { sound?: { active?: [number, number][]; energy_active?: [number, number][]; active_engine?: string | null } }
export type Analyses = Record<string, PlanningSound | null | undefined>

export interface TrackEnvelope { ranges: Range[]; breakpoints: [number, number][]; steps: [number, number][] }
export interface DuckResult {
  status: 'ready' | 'needs_analysis'
  kind: 'speech' | 'sound' | null
  missing: string[]
  not_heard: string[]
  tracks: Record<string, TrackEnvelope>
}

const rhu = (x: number) => Math.floor(x + 0.5)
/** dB rounded to 0.01 (half up); −0 becomes 0. */
export const r2 = (x: number) => Math.floor(x * 100 + 0.5) / 100 + 0

function merge(ranges: Range[], gap = 0): Range[] {
  const out: Range[] = []
  for (const [s, e] of [...ranges].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    if (e <= s) continue
    const last = out[out.length - 1]
    if (last && (s - last[1] < gap || s <= last[1])) last[1] = Math.max(last[1], e)
    else out.push([s, e])
  }
  return out
}

function intersect(a: Range[], b: Range[]): Range[] {
  const out: Range[] = []
  let i = 0, j = 0
  while (i < a.length && j < b.length) {
    const s = Math.max(a[i]![0], b[j]![0]), e = Math.min(a[i]![1], b[j]![1])
    if (s < e) out.push([s, e])
    if (a[i]![1] < b[j]![1]) i += 1
    else j += 1
  }
  return out
}

const heard = (track: AudioTrack, item: AudioItem, solo: boolean) => !item.muted && !track.muted && (!solo || track.solo)

/** The clip's audible part in samples (clip + track + fade gain > −60 dB), or null. */
export function audibleSpan(track: AudioTrack, item: AudioItem, rate: number, solo: boolean): Range | null {
  if (!heard(track, item, solo)) return null
  const g = item.gain_db + track.gain_db
  if (g <= SILENT_DB) return null
  const r = rhu(Math.pow(10, (SILENT_DB - g) / 20) * R_SCALE)
  const aUs = item.start_us + Math.floor((r * item.fade_in_us) / R_SCALE)
  const bUs = itemEnd(item) - Math.floor((r * item.fade_out_us) / R_SCALE)
  const a = loops.nOf(aUs, rate), b = loops.nOf(bUs, rate)
  return a < b ? [a, b] : null
}

const msUs = (sec: number) => Math.floor(sec * 1000 + 0.5) * 1000

/** Source ranges (s) clipped to [in, out) and mapped to timeline samples (through every pass of a loop). */
export function mapRanges(item: AudioItem, src: [number, number][], rate: number): Range[] {
  const out: Range[] = []
  const clipped: Range[] = []
  for (const [rs, re] of src) {
    const s = Math.max(msUs(rs), item.in_us), e = Math.min(msUs(re), item.out_us)
    if (s < e) clipped.push([s, e])
  }
  if (!clipped.length) return out
  if (item.loop) {
    const srcN = clipped.map(([s, e]) => [loops.nOf(s, rate), loops.nOf(e, rate)] as Range)
    for (const seg of loops.loopSegments(item, item.start_us, itemEnd(item), rate)) {
      for (const [s, e] of srcN) {
        const lo = Math.max(s, seg.src_n), hi = Math.min(e, seg.src_n + (seg.end_n - seg.start_n))
        if (lo < hi) out.push([seg.start_n + lo - seg.src_n, seg.start_n + hi - seg.src_n])
      }
    }
    return merge(out)
  }
  for (const [s, e] of clipped) {
    const a = loops.nOf(item.start_us + rhu((s - item.in_us) / item.speed), rate)
    const b = loops.nOf(item.start_us + rhu((e - item.in_us) / item.speed), rate)
    if (a < b) out.push([a, b])
  }
  return merge(out)
}

const rangesOf = (p: PlanningSound | null | undefined, kind: 'speech' | 'sound') =>
  (kind === 'speech' ? p?.sound?.active : p?.sound?.energy_active) ?? []
const hasSilero = (p: PlanningSound | null | undefined) => String(p?.sound?.active_engine ?? '').startsWith(SILERO_PREFIX)
const usable = (p: PlanningSound | null | undefined) => !!p?.sound && Array.isArray(p.sound.active) && Array.isArray(p.sound.energy_active)

function bisectRight(arr: number[], x: number): number {
  let lo = 0, hi = arr.length
  while (lo < hi) { const mid = (lo + hi) >> 1; if (x < arr[mid]!) hi = mid; else lo = mid + 1 }
  return lo
}

function gainAtSample(k: number, R: Range[], starts: number[], A: number, a: number, r: number): number {
  let g = 0
  for (let i = bisectRight(starts, k + a) - 1; i >= 0; i--) {
    const [s, e] = R[i]!
    if (e + r < k) break
    let v: number
    if (s <= k && k <= e) v = -A
    else if (s - a <= k && k < s) v = -A * (k - s + a) / a
    else if (e < k && k <= e + r) v = -A * (e + r - k) / r
    else v = 0
    if (v < g) g = v
  }
  return g
}

/** Corners of the envelope (samples, dB): ramp ends plus release/attack crossings (the lower gain wins). */
export function breakpoints(R: Range[], A: number, a: number, r: number): [number, number][] {
  if (!R.length || A === 0) return []
  const cand = new Set<number>()
  for (const [s, e] of R) { cand.add(Math.max(0, s - a)); cand.add(s); cand.add(e); cand.add(e + r) }
  for (let i = 0; i < R.length; i++) {
    const [, e1] = R[i]!
    for (let j = i + 1; j < R.length; j++) {
      const [s2] = R[j]!
      if (s2 - a >= e1 + r) break
      const num = a * (e1 + r) + r * (s2 - a), den = a + r
      const x = Math.floor((2 * num + den) / (2 * den))
      if (Math.max(e1, s2 - a) <= x && x <= Math.min(e1 + r, s2)) cand.add(x)
    }
  }
  const starts = R.map(([s]) => s)
  const pts = [...cand].sort((x, y) => x - y).map((k) => [k, r2(gainAtSample(k, R, starts, A, a, r))] as [number, number])
  return pts.filter((p, i) => !(i > 0 && i < pts.length - 1 && pts[i - 1]![1] === p[1] && p[1] === pts[i + 1]![1]))
}

/** Held values: every 10 ms on the ramps (on the sample grid), dB rounded to 0.01. */
export function envelopeSteps(bps: [number, number][], rate: number): [number, number][] {
  const out: [number, number][] = []
  const put = (k: number, v: number) => { if (!out.length || out[out.length - 1]![1] !== v) out.push([k, v]) }
  for (let i = 0; i + 1 < bps.length; i++) {
    const [k0, v0] = bps[i]!, [k1, v1] = bps[i + 1]!
    if (v0 === v1) { put(k0, v0); continue }
    const t0 = loops.tOf(k0, rate)
    for (let j = 0; ; j++) {
      const kk = loops.nOf(t0 + j * STEP_US, rate)
      if (kk >= k1) break
      put(kk, r2(v0 + (v1 - v0) * (kk - k0) / (k1 - k0)))
    }
  }
  if (bps.length) put(...bps[bps.length - 1]!)
  return out
}

export function duckEnvelope(doc: Timeline, analyses: Analyses): DuckResult {
  const rate = doc.settings.sample_rate
  const audio = doc.tracks.filter((t): t is AudioTrack => t.kind === 'audio')
  const solo = audio.some((t) => t.solo)
  const ducked = audio.filter((t) => t.duck)
  const relByTrack = new Map<string, { item: AudioItem; span: Range }[]>()
  const missing = new Set<string>(), unheard = new Set<string>()
  for (const T of ducked) {
    const target = merge(T.items.map((it) => [loops.nOf(it.start_us, rate), loops.nOf(itemEnd(it), rate)] as Range))
    const rel: { item: AudioItem; span: Range }[] = []
    for (const tr of audio) {
      if (tr.id === T.id || tr.role !== T.duck!.under) continue
      for (const it of tr.items) {
        const span = audibleSpan(tr, it, rate, solo)
        const ok = span !== null && intersect([span], target).length > 0
        if (ok) {
          rel.push({ item: it, span: span! })
          if (!usable(analyses[it.media_id])) missing.add(it.media_id)
        } else if (!usable(analyses[it.media_id])) unheard.add(it.media_id)
      }
    }
    relByTrack.set(T.id, rel)
  }
  for (const m of missing) unheard.delete(m)
  const sorted = (s: Set<string>) => [...s].sort()
  if (missing.size) return { status: 'needs_analysis', kind: null, missing: sorted(missing), not_heard: sorted(unheard), tracks: {} }
  const all = [...relByTrack.values()].flat()
  const kind: DuckResult['kind'] = all.length ? (all.every(({ item }) => hasSilero(analyses[item.media_id])) ? 'speech' : 'sound') : null
  const gap = loops.nOf(MERGE_GAP_US, rate)
  const tracks: Record<string, TrackEnvelope> = {}
  for (const T of ducked) {
    const d = T.duck!
    const found: Range[] = []
    for (const { item, span } of relByTrack.get(T.id)!) {
      found.push(...intersect(mapRanges(item, rangesOf(analyses[item.media_id], kind!), rate), [span]))
    }
    const R = merge(found, gap)
    const a = Math.max(1, loops.nOf(d.attack_ms * 1000, rate)), r = Math.max(1, loops.nOf(d.release_ms * 1000, rate))
    const bps = breakpoints(R, d.amount_db, a, r)
    tracks[T.id] = {
      ranges: R.map(([s, e]) => [loops.tOf(s, rate), loops.tOf(e, rate)]),
      breakpoints: bps.map(([k, v]) => [loops.tOf(k, rate), v]),
      steps: envelopeSteps(bps, rate).map(([k, v]) => [loops.tOf(k, rate), v]),
    }
  }
  return { status: 'ready', kind, missing: [], not_heard: sorted(unheard), tracks }
}

/** The held step value (dB) at time t: 0 before the first step. */
export function stepAt(steps: [number, number][], tUs: number): number {
  let lo = 0, hi = steps.length
  while (lo < hi) { const mid = (lo + hi) >> 1; if (tUs < steps[mid]![0]) hi = mid; else lo = mid + 1 }
  return lo > 0 ? steps[lo - 1]![1] : 0
}
