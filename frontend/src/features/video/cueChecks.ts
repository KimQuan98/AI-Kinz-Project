// Ticked captions in the caption list (owner request): a list-only set of cue
// ids, separate from the timeline selection, deleted together in one undo step.

/** Tick or untick one cue; with shift, apply the same state to every cue from the anchor to it. */
export function toggleCheck(checked: ReadonlySet<string>, ids: readonly string[], index: number,
  anchor: number | null, shift: boolean): Set<string> {
  const next = new Set(checked)
  const id = ids[index]
  if (id === undefined) return next
  const on = !checked.has(id)
  const [a, b] = shift && anchor != null && anchor < ids.length ? [Math.min(anchor, index), Math.max(anchor, index)] : [index, index]
  for (let i = a; i <= b; i++) {
    if (on) next.add(ids[i]!)
    else next.delete(ids[i]!)
  }
  return next
}

/** Only the ticked ids that still exist on the track, in track order. */
export function liveChecks(checked: ReadonlySet<string>, ids: readonly string[]): string[] {
  return ids.filter((id) => checked.has(id))
}

export type AllState = 'none' | 'some' | 'all'
export function allState(count: number, total: number): AllState {
  return count === 0 ? 'none' : count === total ? 'all' : 'some'
}
