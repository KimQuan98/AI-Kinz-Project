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

/** A render can be ticked for deletion once it has ended and no retry request for it is open. */
export function canDelete(status: string, pending: boolean): boolean {
  return !pending && ENDED.includes(status)
}

/** The ticked renders that can still be deleted, in list order (a render that started again drops out). */
export function deletable(checked: ReadonlySet<string>, list: readonly RenderEntry[], pending: ReadonlySet<string>): string[] {
  return list.filter((r) => checked.has(r.job.id) && canDelete(r.job.status, pending.has(r.job.id))).map((r) => r.job.id)
}

/** What deleting these renders removes: their exported files (count and size), for the confirmation. */
export function deleteSummary(ids: readonly string[], list: readonly RenderEntry[]):
  { renders: number; files: number; bytes: number; names: string[] } {
  const set = new Set(ids)
  const files = list.filter((r) => set.has(r.job.id) && hasFile(r))
  return { renders: set.size, files: files.length, bytes: files.reduce((n, r) => n + (r.output?.size_bytes ?? 0), 0),
    names: files.map((r) => r.output?.filename ?? '') }
}

/** Whether a render has an exported file in the project (the file a delete removes for good). */
export function hasFile(r: RenderEntry): boolean {
  return r.job.status === 'completed' && !!r.output && !r.output.removed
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
