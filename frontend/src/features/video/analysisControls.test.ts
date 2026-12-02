// M5 UX corrections: analysis job states, the per-sequence marks setting,
// clips changed by a drag preview, and Auto Edit's wait for its analyses.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AnalysisJob, AnalysisState, Timeline, VideoAnalysis } from '../../types/video'
import {
  ACTIVE_STATUSES, analysisPhase, changedItemIds, isActiveJob, loadMarksVisible, saveMarksVisible, stoppedMessage, waitOutcome,
} from './analysisControls'

const job = (status: string, extra: Partial<AnalysisJob> = {}): AnalysisJob =>
  ({ id: 'j1', status, progress: 40, step: 'Measuring', error: null, ...extra })
const result = { findings: [] } as unknown as VideoAnalysis
const st = (j: AnalysisJob | null, a: VideoAnalysis | null = null): AnalysisState => ({ analysis: a, job: j })

describe('analysis job states', () => {
  it('uses the backend statuses; "running" and "claimed" are not statuses', () => {
    expect([...ACTIVE_STATUSES]).toEqual(['queued', 'validating', 'scheduled', 'processing'])
    for (const s of ACTIVE_STATUSES) expect(isActiveJob(job(s))).toBe(true)
    for (const s of ['completed', 'failed', 'cancelled', 'interrupted', 'running', 'claimed']) expect(isActiveJob(job(s))).toBe(false)
    expect(isActiveJob(null)).toBe(false)
  })
  it('phase: active, cancelling, cancelled (an earlier result kept), failed, done, none', () => {
    expect(analysisPhase(undefined)).toBe('loading')
    expect(analysisPhase(st(job('queued')))).toBe('active')
    expect(analysisPhase(st(job('validating')))).toBe('active')
    expect(analysisPhase(st(job('scheduled')))).toBe('active')
    expect(analysisPhase(st(job('processing')))).toBe('active')
    expect(analysisPhase(st(job('processing', { cancel_requested: true })))).toBe('cancelling')
    expect(analysisPhase(st(job('cancelled'), result))).toBe('cancelled')
    expect(analysisPhase(st(job('interrupted')))).toBe('interrupted')
    expect(analysisPhase(st(job('failed')))).toBe('failed')
    expect(analysisPhase(st(job('completed'), result))).toBe('done')
    expect(analysisPhase(st(null))).toBe('none')
  })
})

describe('show analysis marks (view setting)', () => {
  beforeEach(() => {
    const store = new Map<string, string>()
    vi.stubGlobal('window', { localStorage: {
      getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v) } } })
  })
  afterEach(() => { vi.unstubAllGlobals() })

  it('is hidden by default and remembered per sequence', () => {
    expect(loadMarksVisible('s1')).toBe(false)
    saveMarksVisible('s1', true)
    expect(loadMarksVisible('s1')).toBe(true)
    expect(loadMarksVisible('s2')).toBe(false)              // another sequence keeps its own setting
    saveMarksVisible('s1', false)
    expect(loadMarksVisible('s1')).toBe(false)
  })
  it('falls back to hidden when storage is unavailable', () => {
    vi.stubGlobal('window', { localStorage: { getItem: () => { throw new Error('blocked') }, setItem: () => { throw new Error('blocked') } } })
    expect(loadMarksVisible('s1')).toBe(false)
    expect(() => saveMarksVisible('s1', true)).not.toThrow()
  })
})

describe('clips changed by a drag preview', () => {
  const S = 1_000_000
  const base = { tracks: [
    { id: 't_v1', kind: 'video', items: [{ id: 'c_1', start_us: 0, in_us: 0, out_us: 5 * S, speed: 1 },
      { id: 'c_2', start_us: 5 * S, in_us: 0, out_us: 5 * S, speed: 1 }] },
    { id: 't_a1', kind: 'audio', items: [{ id: 'c_3', start_us: 0, in_us: 0, out_us: 5 * S, speed: 1 }] },
    { id: 't_c1', kind: 'caption', cues: [] }] } as unknown as Timeline
  const edit = (fn: (d: Timeline) => void) => { const d = structuredClone(base); fn(d); return d }
  const items = (d: Timeline, k: number) => (d.tracks[k] as { items: { start_us: number; in_us: number; out_us: number }[] }).items

  it('moved and trimmed clips (and their linked partners) are changed; the rest are not', () => {
    expect(changedItemIds(base, null).size).toBe(0)
    expect(changedItemIds(base, base).size).toBe(0)
    const moved = edit((d) => { items(d, 0)[0]!.start_us = 2 * S; items(d, 1)[0]!.start_us = 2 * S })
    expect([...changedItemIds(base, moved)].sort()).toEqual(['c_1', 'c_3'])
    const trimmed = edit((d) => { items(d, 0)[1]!.in_us = S })
    expect([...changedItemIds(base, trimmed)]).toEqual(['c_2'])
    const otherTrack = edit((d) => { (d.tracks[0] as { id: string }).id = 't_v2' })
    expect([...changedItemIds(base, otherTrack)].sort()).toEqual(['c_1', 'c_2'])
  })
})

describe('Auto Edit waiting for its analyses', () => {
  const wait = { media: ['m1', 'm2'], jobs: { m1: 'j1', m2: 'j2' } }
  const j = (id: string, status: string) => ({ ...job(status), id })

  it('waits, then is ready only when every file has a completed analysis', () => {
    expect(waitOutcome(null, {})).toBeNull()
    expect(waitOutcome(wait, { m1: st(j('j1', 'processing')), m2: st(j('j2', 'queued')) })).toEqual({ kind: 'waiting' })
    expect(waitOutcome(wait, { m1: st(j('j1', 'completed'), result), m2: st(j('j2', 'processing')) })).toEqual({ kind: 'waiting' })
    expect(waitOutcome(wait, { m1: st(j('j1', 'completed'), result), m2: st(j('j2', 'completed'), result) })).toEqual({ kind: 'ready' })
  })
  it('stops (never stuck, no plan from missing data) when an awaited job is cancelled, interrupted or fails', () => {
    for (const status of ['cancelled', 'interrupted', 'failed'] as const) {
      const o = waitOutcome(wait, { m1: st(j('j1', 'completed'), result), m2: st(j('j2', status)) })
      expect(o).toMatchObject({ kind: 'stopped', status, media: 'm2' })
    }
    const o = waitOutcome(wait, { m1: st(j('j1', 'cancelled')), m2: st(j('j2', 'processing')) })
    expect(o?.kind === 'stopped' && stoppedMessage(o, 'talk.mp4')).toBe(
      'The analysis of “talk.mp4” was cancelled. No plan was made. Choose Plan to try again.')
  })
  it('an older cancelled job of the same file does not stop a new wait', () => {
    expect(waitOutcome({ media: ['m1'], jobs: { m1: 'j9' } }, { m1: st(j('j1', 'cancelled')) })).toEqual({ kind: 'waiting' })
  })
})
