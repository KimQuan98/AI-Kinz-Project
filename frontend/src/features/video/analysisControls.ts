// M5 UX corrections (pure, unit-tested): analysis job states for the Analyze
// tab, the per-sequence "show analysis marks" view setting, and whether Auto
// Edit can stop waiting for its analyses.
import type { AnalysisJob, AnalysisState } from '../../types/video'

/** The backend's job statuses (studio_api/jobs/repository.py). */
export const ACTIVE_STATUSES = ['queued', 'validating', 'scheduled', 'processing'] as const
export const TERMINAL_STATUSES = ['completed', 'failed', 'cancelled', 'interrupted'] as const

export const isActiveJob = (job: AnalysisJob | null | undefined): boolean =>
  !!job && (ACTIVE_STATUSES as readonly string[]).includes(job.status)
export const isTerminal = (status: string) => (TERMINAL_STATUSES as readonly string[]).includes(status)

export type AnalysisPhase = 'loading' | 'active' | 'cancelling' | 'cancelled' | 'failed' | 'interrupted' | 'done' | 'none'

/** What the Analyze tab shows for one file. A cancelled or failed NEW job
 *  never hides an earlier completed result: `done` is reported alongside. */
export function analysisPhase(state: AnalysisState | undefined): AnalysisPhase {
  if (!state) return 'loading'
  const job = state.job
  if (job && isActiveJob(job)) return job.cancel_requested ? 'cancelling' : 'active'
  if (job?.status === 'cancelled') return 'cancelled'
  if (job?.status === 'failed') return 'failed'
  if (job?.status === 'interrupted') return 'interrupted'
  return state.analysis ? 'done' : 'none'
}

// ── timeline: show or hide the M4 analysis marks (this browser only) ────────

const marksKey = (sid: string) => `aikinz.video.marks.${sid}`

/** Hidden by default; remembered per sequence; never part of the document. */
export function loadMarksVisible(sid: string): boolean {
  try { return window.localStorage.getItem(marksKey(sid)) === '1' } catch { return false }
}

export function saveMarksVisible(sid: string, on: boolean): void {
  try { window.localStorage.setItem(marksKey(sid), on ? '1' : '0') } catch { /* storage unavailable */ }
}

// ── Auto Edit waiting for the analyses it started ──────────────────────────

export interface AnalysisWait { media: string[]; jobs: Record<string, string | null> }

export type WaitOutcome =
  | { kind: 'waiting' }
  | { kind: 'ready' }
  | { kind: 'stopped'; status: 'cancelled' | 'interrupted' | 'failed'; media: string; error: string | null }

/** Auto Edit planned only after every file it waits for has a completed
 *  analysis. If a job it waits for (tracked by id, so an older cancelled job
 *  does not count) is cancelled, interrupted or fails, waiting stops: no plan
 *  is requested from missing data, and the user can plan again. */
export function waitOutcome(wait: AnalysisWait | null, byId: Record<string, AnalysisState | undefined>): WaitOutcome | null {
  if (!wait) return null
  let ready = true
  for (const mid of wait.media) {
    const st = byId[mid]
    const job = st?.job ?? null
    const tracked = wait.jobs[mid]
    if (job && tracked && job.id === tracked && (job.status === 'cancelled' || job.status === 'interrupted' || job.status === 'failed'))
      return { kind: 'stopped', status: job.status, media: mid, error: job.error }
    if (!st?.analysis || isActiveJob(job)) ready = false
  }
  return ready ? { kind: 'ready' } : { kind: 'waiting' }
}

export function stoppedMessage(o: Extract<WaitOutcome, { kind: 'stopped' }>, name: string): string {
  const what = o.status === 'cancelled' ? 'was cancelled' : o.status === 'interrupted' ? 'was interrupted' : 'failed'
  return `The analysis of “${name}” ${what}${o.error && o.status !== 'cancelled' ? ` (${o.error})` : ''}. `
    + 'No plan was made. Choose Plan to try again.'
}
