// Looped audio items (PHASE3_M6_PLAN §5.3). The TypeScript twin of
// studio_api/video/loops.py: integer samples at the sequence rate R on the
// audio grid n(t) = frameOf(t, R/1), t(n) = timeOf(n, R/1). Both are checked
// against tests/fixtures/loop/*.json.
//
//   B = n(out) − n(in), L = n(length_us), φ = n(phase_us), S = n(start_us)
//   timeline sample S + k plays source sample n(in) + ((φ + k) mod B)
import type { AudioItem } from '../../types/video'
import { frameOf, timeOf } from './time'

export const BODY_MIN_S = 1
export const BODY_MAX_S = 600
export const BUDGET_BYTES = 512 * 1024 * 1024
export const DEFAULT_CHANNELS = 2

export type Loop = { length_us: number; phase_us: number }
export type LoopItem = AudioItem & { loop: Loop }
export interface LoopParams { S: number; B: number; L: number; phi: number; I: number }

export const nOf = (tUs: number, rate: number) => frameOf(tUs, { num: rate, den: 1 })
export const tOf = (n: number, rate: number) => timeOf(n, { num: rate, den: 1 })

export function isLooped(it: { loop?: Loop | null }): it is { loop: Loop } {
  return !!it.loop
}

const mod = (a: number, b: number) => ((a % b) + b) % b

export function params(it: AudioItem, rate: number): LoopParams {
  const lp = it.loop!
  const I = nOf(it.in_us, rate)
  return { S: nOf(it.start_us, rate), B: nOf(it.out_us, rate) - I, L: nOf(lp.length_us, rate), phi: nOf(lp.phase_us, rate), I }
}

export const sourceIndex = (p: LoopParams, k: number) => p.I + mod(p.phi + k, p.B)

/** Snap a looped item's times to the sample grid (in place). */
export function normalise(it: AudioItem, rate: number): void {
  if (!it.loop) return
  it.start_us = tOf(nOf(it.start_us, rate), rate)
  it.in_us = tOf(nOf(it.in_us, rate), rate)
  it.out_us = tOf(nOf(it.out_us, rate), rate)
  it.loop = { length_us: tOf(nOf(it.loop.length_us, rate), rate), phase_us: tOf(nOf(it.loop.phase_us, rate), rate) }
}

function withLoop(it: AudioItem, rate: number, startN: number, lengthN: number, phaseN: number): AudioItem {
  return { ...structuredClone(it), start_us: tOf(startN, rate), loop: { length_us: tOf(lengthN, rate), phase_us: tOf(phaseN, rate) } }
}

/** The part of a looped item covering timeline samples [a, b), S ≤ a < b ≤ S + L. */
export function loopPiece(it: AudioItem, a: number, b: number, rate: number): AudioItem {
  const p = params(it, rate)
  if (!(p.S <= a && a < b && b <= p.S + p.L)) throw new Error(`loopPiece: [${a}, ${b}) is not inside [${p.S}, ${p.S + p.L})`)
  return withLoop(it, rate, a, b - a, mod(p.phi + (a - p.S), p.B))
}

// ── edits (the same as loops.py; tests/fixtures/loop) ─────────────────────

export function loopMove(it: AudioItem, startN: number, rate: number): AudioItem {
  const p = params(it, rate)
  return withLoop(it, rate, startN, p.L, p.phi)
}

export function loopTrimEnd(it: AudioItem, d: number, rate: number): AudioItem {
  const p = params(it, rate)
  return withLoop(it, rate, p.S, p.L + d, p.phi)
}

/** start' = S + d, L' = L − d, φ' = (φ + d) mod B (non-negative mod for d < 0). */
export function loopTrimStart(it: AudioItem, d: number, rate: number): AudioItem {
  const p = params(it, rate)
  return withLoop(it, rate, p.S + d, p.L - d, mod(p.phi + d, p.B))
}

export function loopSplit(it: AudioItem, at: number, rate: number): [AudioItem, AudioItem] {
  const p = params(it, rate)
  const left = loopPiece(it, p.S, at, rate), right = loopPiece(it, at, p.S + p.L, rate)
  left.fade_out_us = 0; right.fade_in_us = 0; right.transition_in = null
  return [left, right]
}

export function loopLiftRange(it: AudioItem, a: number, b: number, rate: number): AudioItem[] {
  const p = params(it, rate)
  const out: AudioItem[] = []
  if (a > p.S) { const l = loopPiece(it, p.S, a, rate); l.fade_out_us = 0; out.push(l) }
  if (b < p.S + p.L) { const r = loopPiece(it, b, p.S + p.L, rate); r.fade_in_us = 0; r.transition_in = null; out.push(r) }
  return out
}

export function loopRippleRange(it: AudioItem, a: number, b: number, rate: number): AudioItem[] {
  const pieces = loopLiftRange(it, a, b, rate)
  const p = params(it, rate)
  if (b < p.S + p.L) pieces[pieces.length - 1]!.start_us = tOf(a, rate)
  return pieces
}

export function canRemoveLoop(it: AudioItem, rate: number): boolean {
  const p = params(it, rate)
  return p.L <= p.B - p.phi
}

/** Only when L ≤ B − φ: a plain item with in' = in + φ, out' = in' + L (identical audio). */
export function removeLoopItem(it: AudioItem, rate: number): AudioItem {
  const p = params(it, rate)
  if (p.L > p.B - p.phi) throw new Error('removing the loop would change the sound')
  const q = structuredClone(it)
  delete q.loop
  q.start_us = tOf(p.S, rate)
  q.in_us = tOf(p.I + p.phi, rate)
  q.out_us = tOf(p.I + p.phi + p.L, rate)
  return q
}

/** L = end − start (end: the picture's end, or the sequence end). */
export function loopToFillItem(it: AudioItem, endUs: number, rate: number): AudioItem {
  const S = nOf(it.start_us, rate)
  const L = nOf(endUs, rate) - S
  if (L < 1) throw new Error('nothing to fill after this clip')
  if (!it.loop) return withLoop({ ...it, loop: { length_us: 0, phase_us: 0 } }, rate, S, L, 0)
  return withLoop(it, rate, S, L, params(it, rate).phi)
}

// ── drawing and scheduling ─────────────────────────────────────────────────

export interface LoopSegment {
  start_n: number; end_n: number; src_n: number; pass_start: boolean
  start_us: number; end_us: number; src_us: number
}

/** One entry per pass inside [aUs, bUs): the timeline start/end and the source start. */
export function loopSegments(it: AudioItem, aUs: number, bUs: number, rate: number): LoopSegment[] {
  const { S, B, L, phi, I } = params(it, rate)
  const a = Math.max(S, nOf(aUs, rate)), b = Math.min(S + L, nOf(bUs, rate))
  const out: LoopSegment[] = []
  if (a >= b) return out
  let k = a - S
  while (S + k < b) {
    const pos = mod(phi + k, B)
    const run = Math.min(B - pos, b - (S + k))
    const s0 = S + k
    out.push({ start_n: s0, end_n: s0 + run, src_n: I + pos, pass_start: pos === 0 && k > 0,
      start_us: tOf(s0, rate), end_us: tOf(s0 + run, rate), src_us: tOf(I + pos, rate) })
    k += run
  }
  return out
}

/** Timeline samples where a new pass begins inside the item. */
export function loopBoundaries(it: AudioItem, rate: number): number[] {
  const p = params(it, rate)
  const out: number[] = []
  for (let k = p.B - p.phi; k < p.L; k += p.B) out.push(p.S + k)
  return out
}

export function costBytes(it: AudioItem, channels: number | null | undefined, rate: number): number {
  return params(it, rate).B * (channels || DEFAULT_CHANNELS) * 4
}

export function budgetMessage(total: number): string {
  return `Looped music uses too much memory (${(total / (1024 * 1024)).toFixed(1)} MiB of ${BUDGET_BYTES / (1024 * 1024)} MiB): shorten a loop body.`
}

export function playsTimes(it: AudioItem, rate: number): number {
  const p = params(it, rate)
  return p.L / p.B
}

/** Where a looped clip is at timeline time t: its pass index and the source time (s). */
export function loopPosition(it: AudioItem, tUs: number, rate: number): { pass: number; sourceS: number; nextWrapUs: number } {
  const p = params(it, rate)
  const k = Math.max(0, Math.min(p.L - 1, nOf(tUs, rate) - p.S))
  const pass = Math.floor((p.phi + k) / p.B)
  const pos = mod(p.phi + k, p.B)
  const nextWrap = p.S + (pass + 1) * p.B - p.phi
  return { pass, sourceS: (p.I + pos) / rate, nextWrapUs: tOf(Math.min(nextWrap, p.S + p.L), rate) }
}
