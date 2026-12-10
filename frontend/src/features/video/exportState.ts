import type { Job } from '../../types/api'
import type { RenderEntry } from '../../types/video'

// Render history state for the Export manager. A retry of a render runs the same
// job again (same id), so an entry is updated in place and never duplicated.

export const ENDED = ['completed', 'failed', 'cancelled', 'interrupted']
export const RETRYABLE = ['failed', 'cancelled', 'interrupted']

/** Retry is offered on a render that ended without its file, while no retry request for it is in flight. */
export function canRetry(status: string, pending: boolean): boolean {
  return !pending && RETRYABLE.includes(status)
}

/** A job update (socket event or retry response) applied to the entry of the same render. */
export function applyJob(list: RenderEntry[], job: Partial<Job> & { id: string }): RenderEntry[] {
  let hit = false
  const out = list.map((r) => {
    if (r.job.id !== job.id) return r
    hit = true
    const j = { ...r.job }
    for (const [k, v] of Object.entries(job)) if (v !== undefined) (j as Record<string, unknown>)[k] = v
    return { ...r, job: j as RenderEntry['job'] }
  })
  return hit ? out : list
}

/** One retry request per render at a time: a second click before the first answers does nothing. */
export class RetryGate {
  private busy = new Set<string>()
  begin(id: string): boolean {
    if (this.busy.has(id)) return false
    this.busy.add(id)
    return true
  }
  end(id: string): void { this.busy.delete(id) }
  has(id: string): boolean { return this.busy.has(id) }
}
