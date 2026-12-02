// M5 UX corrections: analysis job states, the per-sequence marks setting,
// and Auto Edit's wait for its analyses.
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AnalysisJob, AnalysisState, VideoAnalysis } from '../../types/video'
import {
  ACTIVE_STATUSES, analysisPhase, isActiveJob, loadMarksVisible, saveMarksVisible, stoppedMessage, waitOutcome,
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

describe('clip layers (video-studio.css)', () => {
  const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '../../styles/video-studio.css'), 'utf8')
  const rule = (sel: string) => {
    const at = css.indexOf(`\n${sel} {`)               // the rule that starts a line with exactly this selector
    if (at < 0) throw new Error(`no rule ${sel}`)
    return css.slice(css.indexOf('{', at) + 1, css.indexOf('}', at))
  }
  const z = (sel: string) => Number(/z-index:\s*(\d+)/.exec(rule(sel))?.[1])

  it('each clip is a stacking context: thumbnails < analysis marks < label < resize handles', () => {
    expect(rule('.tl-clip')).toMatch(/isolation:\s*isolate/)       // marks stay inside (and visible in) their clip
    expect(rule('.clip-strip')).not.toMatch(/z-index/)
    expect(rule('.clip-wave')).not.toMatch(/z-index/)
    expect(z('.tl-clip .clip-mark')).toBe(1)
    expect(z('.clip-label')).toBeGreaterThan(z('.tl-clip .clip-mark'))
    expect(z('.clip-edge')).toBeGreaterThan(z('.clip-label'))
  })

  it('the track-name column covers everything scrolled under it (playhead, plan shading, snap and drop lines)', () => {
    const head = z('.tl-track-head')
    for (const sel of ['.tl-playhead', '.tl-plan-cut', '.tl-plan-cut.hl', '.tl-snapline', '.tl-drop', '.tl-ruler'])
      expect(head).toBeGreaterThan(z(sel))
    expect(z('.tl-corner')).toBeGreaterThan(head)
  })

  it('the Analyze tab button never shrinks below its text (a long file name wraps instead)', () => {
    expect(rule('.analysis-head > .btn')).toMatch(/flex:\s*none/)
    expect(rule('.analysis-head .meta-title')).toMatch(/min-width:\s*0/)
  })
})
