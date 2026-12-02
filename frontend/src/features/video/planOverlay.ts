// How a CutPlan is shown on the timeline (PHASE3_M5_PLAN §5). Pure and
// unit-tested. Times are in the BASE revision's coordinates, like the plan.
import type { CutPlan, Timeline } from '../../types/video'

export interface PlanShading {
  ranges: [number, number][]          // enabled removals, merged
  tracks: Set<string>                 // shaded tracks: the plan's ripple_tracks
  unaffected: Set<string>             // audio tracks the plan leaves alone (music by default)
  ticks: { at: number; kind: 'marker' | 'split'; id: string; label: string }[]
}

export function planShading(plan: CutPlan, enabled: ReadonlySet<string>, doc: Timeline): PlanShading {
  const rs: [number, number][] = plan.ops
    .filter((o) => o.op === 'remove_range' && enabled.has(o.id))
    .map((o) => [o.start_us!, o.end_us!] as [number, number])
    .sort((a, b) => a[0] - b[0])
  const ranges: [number, number][] = []
  for (const [s, e] of rs) {
    const last = ranges[ranges.length - 1]
    if (last && s <= last[1]) last[1] = Math.max(last[1], e)
    else ranges.push([s, e])
  }
  const tracks = new Set(plan.ripple_tracks)
  const unaffected = new Set(doc.tracks.filter((t) => t.kind === 'audio' && !tracks.has(t.id)).map((t) => t.id))
  const ticks = plan.ops
    .filter((o) => (o.op === 'add_marker' || o.op === 'split_at') && enabled.has(o.id))
    .map((o) => ({ at: o.at_us!, kind: o.op === 'add_marker' ? 'marker' as const : 'split' as const, id: o.id,
      label: o.label ?? 'Split' }))
  return { ranges, tracks, unaffected, ticks }
}

/** Shaded spans in px for one lane. */
export function shadeGeometry(ranges: readonly [number, number][], pps: number): { left: number; width: number }[] {
  return ranges.map(([s, e]) => ({ left: (s / 1e6) * pps, width: Math.max(2, ((e - s) / 1e6) * pps) }))
}

export interface PlanTotals { enabled: number; of: number; removedUs: number }

export function planTotals(plan: CutPlan, enabled: ReadonlySet<string>): PlanTotals {
  const ops = plan.ops.filter((o) => o.op !== 'keep_only_ranges')
  const removed = planShading(plan, enabled, { tracks: [] } as unknown as Timeline).ranges
  return { enabled: ops.filter((o) => enabled.has(o.id)).length, of: ops.length,
    removedUs: removed.reduce((n, [s, e]) => n + (e - s), 0) }
}
