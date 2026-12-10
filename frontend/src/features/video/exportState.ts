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

/** The delete selection of the Export manager: the ticked renders and whether the confirmation is open.
 *  The confirmation describes exactly this selection, so every change to the ticks closes it. A render
 *  leaves the selection for good when it starts again (retry requested, queued or rendering) or leaves the
 *  list: when it ends again it is not ticked, and deleting it needs a new tick from the owner. */
export interface Selection { checked: ReadonlySet<string>; confirming: boolean }
export type SelectionAction =
  | { type: 'toggle'; id: string }
  | { type: 'set'; ids: readonly string[] }                    // Select all / Clear
  | { type: 'confirm' } | { type: 'cancel' }
  | { type: 'retry'; id: string }                              // a retry request begins
  | { type: 'job'; id: string; status: string }                // a job update (socket or retry answer)
  | { type: 'list'; list: readonly RenderEntry[] }             // the history was loaded again
  | { type: 'deleted' }

export const NO_SELECTION: Selection = { checked: new Set(), confirming: false }

function drop(s: Selection, keep: (id: string) => boolean): Selection {
  const kept = [...s.checked].filter(keep)
  return kept.length === s.checked.size ? s : { checked: new Set(kept), confirming: false }
}

export function selection(s: Selection, a: SelectionAction): Selection {
  switch (a.type) {
    case 'toggle': {
      const n = new Set(s.checked)
      if (n.has(a.id)) n.delete(a.id); else n.add(a.id)
      return { checked: n, confirming: false }
    }
    case 'set': return { checked: new Set(a.ids), confirming: false }
    case 'confirm': return s.checked.size ? { ...s, confirming: true } : s
    case 'cancel': return s.confirming ? { ...s, confirming: false } : s
    case 'retry': return drop(s, (id) => id !== a.id)
    case 'job': return ENDED.includes(a.status) ? s : drop(s, (id) => id !== a.id)
    case 'list': {
      const ended = new Set(a.list.filter((r) => ENDED.includes(r.job.status)).map((r) => r.job.id))
      return drop(s, (id) => ended.has(id))
    }
    case 'deleted': return NO_SELECTION
  }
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
